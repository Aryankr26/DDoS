#include "graph_common.hpp"
#include "mpi_common.hpp"

#include <mpi.h>
#include <omp.h>

#include <exception>

namespace {

void processChunkOpenMp(
    const std::vector<std::string>& lines,
    const std::string& capture,
    int thread_count,
    graph::LocalResult& result) {
    std::vector<graph::RawFlow> parsed(lines.size());
    std::vector<std::exception_ptr> parse_errors(lines.size());
#pragma omp parallel for num_threads(thread_count) schedule(static)
    for (long long i = 0; i < static_cast<long long>(lines.size()); ++i) {
        const auto index = static_cast<std::size_t>(i);
        try {
            parsed[index] = graph::parseRawFlow(lines[index]);
        } catch (...) {
            parse_errors[index] = std::current_exception();
        }
    }
    for (const auto& error : parse_errors) {
        if (error) {
            std::rethrow_exception(error);
        }
    }

    std::vector<graph::LocalResult> thread_results(
        static_cast<std::size_t>(thread_count));
    std::vector<std::exception_ptr> aggregation_errors(lines.size());
#pragma omp parallel num_threads(thread_count)
    {
        auto& local = thread_results[
            static_cast<std::size_t>(omp_get_thread_num())];
#pragma omp for schedule(static)
        for (long long i = 0; i < static_cast<long long>(parsed.size()); ++i) {
            const auto index = static_cast<std::size_t>(i);
            try {
                local.add(capture, parsed[index]);
            } catch (...) {
                aggregation_errors[index] = std::current_exception();
            }
        }
    }
    for (const auto& error : aggregation_errors) {
        if (error) {
            std::rethrow_exception(error);
        }
    }
    for (const auto& local : thread_results) {
        result.merge(local);
    }
}

std::uint64_t processFileHybrid(
    const graph::InputFile& file,
    const graph::Options& options,
    graph::LocalResult& result) {
    std::ifstream input(file.path);
    if (!input) {
        throw std::runtime_error("Cannot open input file: " + file.path.string());
    }
    std::string line;
    if (!std::getline(input, line)) {
        throw std::runtime_error("Empty CSV file: " + file.path.string());
    }

    const std::string capture = file.path.parent_path().filename().string();
    std::vector<std::string> lines;
    lines.reserve(options.chunk_size);
    std::uint64_t rows = 0;
    while (std::getline(input, line)) {
        if (options.max_rows_per_file > 0 &&
            rows >= options.max_rows_per_file) {
            break;
        }
        lines.push_back(std::move(line));
        ++rows;
        if (lines.size() == options.chunk_size) {
            processChunkOpenMp(lines, capture, options.threads, result);
            lines.clear();
        }
    }
    if (!lines.empty()) {
        processChunkOpenMp(lines, capture, options.threads, result);
    }
    if (rows == 0) {
        throw std::runtime_error("No data rows in " + file.path.string());
    }
    return rows;
}

}  // namespace

int main(int argc, char** argv) {
    int initialized = 0;
    MPI_Initialized(&initialized);
    if (!initialized && MPI_Init(&argc, &argv) != MPI_SUCCESS) {
        std::cerr << "MPI_Init failed\n";
        return 1;
    }

    int rank = 0;
    int rank_count = 1;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &rank_count);
    MPI_Comm_set_errhandler(MPI_COMM_WORLD, MPI_ERRORS_RETURN);

    try {
        const graph::Options options = graph::parseOptions(argc, argv);
        omp_set_dynamic(0);
        omp_set_num_threads(options.threads);
        const auto files = graph::findInputFiles(options.input);
        const auto assignments = graph::assignFilesBySize(files, rank_count);
        graph::LocalResult local;

        graph_mpi::checkMpi(
            MPI_Barrier(MPI_COMM_WORLD), "MPI_Barrier(start)");
        const double start_time = MPI_Wtime();
        for (const auto& file : assignments[static_cast<std::size_t>(rank)]) {
            const auto rows = processFileHybrid(file, options, local);
            std::cout << "rank=" << rank << " " << file.path.string()
                      << " rows=" << rows << '\n';
        }

        graph::LocalResult combined;
        graph_mpi::gatherResults(local, rank, rank_count, combined);
        if (rank == 0) {
            graph::writeGraphOutput(options.output, combined);
        }

        const double elapsed = MPI_Wtime() - start_time;
        double wall_seconds = 0;
        graph_mpi::checkMpi(
            MPI_Reduce(
                &elapsed,
                &wall_seconds,
                1,
                MPI_DOUBLE,
                MPI_MAX,
                0,
                MPI_COMM_WORLD),
            "MPI_Reduce(wall time)");
        if (rank == 0) {
            graph::appendBenchmark(
                options.benchmark,
                "hybrid",
                rank_count,
                options.threads,
                combined,
                wall_seconds);
            std::cout << "mode=hybrid ranks=" << rank_count
                      << " threads_per_rank=" << options.threads
                      << " flows=" << combined.total_flows
                      << " windows=" << combined.windows.size()
                      << " unique_edges=" << combined.edges.size()
                      << " wall_seconds=" << wall_seconds
                      << " flows_per_second="
                      << combined.total_flows / wall_seconds << '\n'
                      << "output=" << options.output.string() << '\n';
        }
        MPI_Finalize();
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "rank=" << rank << " error: " << error.what() << '\n';
        MPI_Abort(MPI_COMM_WORLD, 1);
        return 1;
    }
}
