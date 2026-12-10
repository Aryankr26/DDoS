#include "graph_common.hpp"
#include "mpi_common.hpp"

#include <mpi.h>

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
        if (options.threads != 1) {
            throw std::runtime_error(
                "The MPI-only program does not use --threads");
        }
        const auto files = graph::findInputFiles(options.input);
        const auto assignments = graph::assignFilesBySize(files, rank_count);
        graph::LocalResult local;

        graph_mpi::checkMpi(
            MPI_Barrier(MPI_COMM_WORLD), "MPI_Barrier(start)");
        const double start_time = MPI_Wtime();
        for (const auto& file : assignments[static_cast<std::size_t>(rank)]) {
            const auto rows = graph::processFileSerial(
                file, options.max_rows_per_file, local);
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
                options.benchmark, "mpi", rank_count, 1, combined, wall_seconds);
            std::cout << "mode=mpi ranks=" << rank_count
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
