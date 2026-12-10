#pragma once

#include <algorithm>
#include <array>
#include <charconv>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <string_view>
#include <system_error>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace graph {

namespace fs = std::filesystem;

struct Options {
    fs::path input;
    fs::path output;
    fs::path benchmark;
    std::size_t chunk_size = 200000;
    std::uint64_t max_rows_per_file = 0;
    int threads = 1;
};

struct RawFlow {
    std::string window_start;
    std::string source;
    std::string destination;
    bool ddos = false;
    double packets = 0;
    double bytes = 0;
    double duration = 0;
};

struct WindowKey {
    std::string capture;
    std::string start;

    bool operator==(const WindowKey& other) const {
        return capture == other.capture && start == other.start;
    }
};

struct WindowKeyHash {
    std::size_t operator()(const WindowKey& key) const {
        std::size_t value = std::hash<std::string>{}(key.capture);
        value ^= std::hash<std::string>{}(key.start) +
                 0x9e3779b9 + (value << 6) + (value >> 2);
        return value;
    }
};

struct EdgeKey {
    WindowKey window;
    std::string source;
    std::string destination;

    bool operator==(const EdgeKey& other) const {
        return window == other.window && source == other.source &&
               destination == other.destination;
    }
};

struct EdgeKeyHash {
    std::size_t operator()(const EdgeKey& key) const {
        std::size_t value = WindowKeyHash{}(key.window);
        value ^= std::hash<std::string>{}(key.source) +
                 0x9e3779b9 + (value << 6) + (value >> 2);
        value ^= std::hash<std::string>{}(key.destination) +
                 0x9e3779b9 + (value << 6) + (value >> 2);
        return value;
    }
};

struct WindowStats {
    std::uint64_t flows = 0;
    std::uint64_t ddos_flows = 0;
    double packets = 0;
    double bytes = 0;
    double duration = 0;

    void add(const WindowStats& other) {
        flows += other.flows;
        ddos_flows += other.ddos_flows;
        packets += other.packets;
        bytes += other.bytes;
        duration += other.duration;
    }
};

struct EdgeStats {
    std::uint64_t flows = 0;
    double packets = 0;
    double bytes = 0;

    void add(const EdgeStats& other) {
        flows += other.flows;
        packets += other.packets;
        bytes += other.bytes;
    }
};

struct LocalResult {
    std::unordered_map<WindowKey, WindowStats, WindowKeyHash> windows;
    std::unordered_map<EdgeKey, EdgeStats, EdgeKeyHash> edges;
    std::uint64_t total_flows = 0;

    void add(const std::string& capture, const RawFlow& flow) {
        const WindowKey window{capture, flow.window_start};
        auto& window_stats = windows[window];
        ++window_stats.flows;
        window_stats.ddos_flows += flow.ddos;
        window_stats.packets += flow.packets;
        window_stats.bytes += flow.bytes;
        window_stats.duration += flow.duration;

        auto& edge_stats =
            edges[{window, flow.source, flow.destination}];
        ++edge_stats.flows;
        edge_stats.packets += flow.packets;
        edge_stats.bytes += flow.bytes;
        ++total_flows;
    }

    void merge(const LocalResult& other) {
        for (const auto& entry : other.windows) {
            windows[entry.first].add(entry.second);
        }
        for (const auto& entry : other.edges) {
            edges[entry.first].add(entry.second);
        }
        total_flows += other.total_flows;
    }
};

struct InputFile {
    fs::path path;
    std::uintmax_t bytes = 0;
};

std::string_view trim(std::string_view value) {
    while (!value.empty() &&
           (value.front() == ' ' || value.front() == '\t' ||
            value.front() == '\r' || value.front() == '\n')) {
        value.remove_prefix(1);
    }
    while (!value.empty() &&
           (value.back() == ' ' || value.back() == '\t' ||
            value.back() == '\r' || value.back() == '\n')) {
        value.remove_suffix(1);
    }
    if (value.size() >= 2 && value.front() == '"' && value.back() == '"') {
        value.remove_prefix(1);
        value.remove_suffix(1);
    }
    return value;
}

double parseNumber(std::string_view value, const char* field) {
    value = trim(value);
    double result = 0;
    const auto parsed = std::from_chars(
        value.data(),
        value.data() + value.size(),
        result,
        std::chars_format::general);
    if (parsed.ec != std::errc{} ||
        parsed.ptr != value.data() + value.size() ||
        !std::isfinite(result)) {
        throw std::runtime_error(std::string("Invalid numeric value in ") + field);
    }
    return result;
}

std::string makeWindowStart(std::string_view timestamp) {
    timestamp = trim(timestamp);
    if (timestamp.size() < 19 || timestamp[4] != '-' ||
        timestamp[7] != '-' || timestamp[10] != ' ' ||
        timestamp[13] != ':' || timestamp[16] != ':') {
        throw std::runtime_error("Unexpected Timestamp format");
    }
    for (const std::size_t index : {std::size_t{17}, std::size_t{18}}) {
        if (timestamp[index] < '0' || timestamp[index] > '9') {
            throw std::runtime_error("Invalid seconds in Timestamp");
        }
    }
    const int second =
        (timestamp[17] - '0') * 10 + (timestamp[18] - '0');
    if (second > 59) {
        throw std::runtime_error("Invalid seconds in Timestamp");
    }
    const int floored_second = second - second % 5;
    std::string result(timestamp.substr(0, 19));
    result[17] = static_cast<char>('0' + floored_second / 10);
    result[18] = static_cast<char>('0' + floored_second % 10);
    return result;
}

RawFlow parseRawFlow(const std::string& line) {
    std::array<std::string_view, 13> fields;
    std::size_t start = 0;
    for (std::size_t i = 0; i < fields.size(); ++i) {
        const std::size_t comma = line.find(',', start);
        if (comma == std::string::npos) {
            throw std::runtime_error("CSV row has fewer than 13 fields");
        }
        fields[i] = std::string_view(line).substr(start, comma - start);
        start = comma + 1;
    }
    const std::size_t final_comma = line.rfind(',');
    if (final_comma == std::string::npos || final_comma < start) {
        throw std::runtime_error("CSV row has no final Label field");
    }

    std::string label(trim(std::string_view(line).substr(final_comma + 1)));
    if (label.empty()) {
        throw std::runtime_error("Encountered an empty Label value");
    }
    std::transform(
        label.begin(),
        label.end(),
        label.begin(),
        [](unsigned char ch) { return static_cast<char>(std::toupper(ch)); });

    const std::string source(trim(fields[2]));
    const std::string destination(trim(fields[4]));
    if (source.empty() || destination.empty()) {
        throw std::runtime_error("Encountered an empty IP address");
    }

    return {
        makeWindowStart(fields[7]),
        source,
        destination,
        label != "BENIGN",
        parseNumber(fields[9], "Total Fwd Packets") +
            parseNumber(fields[10], "Total Backward Packets"),
        parseNumber(fields[11], "Total Length of Fwd Packets") +
            parseNumber(fields[12], "Total Length of Bwd Packets"),
        parseNumber(fields[8], "Flow Duration"),
    };
}

std::vector<InputFile> findInputFiles(const fs::path& input) {
    std::vector<InputFile> files;
    for (const char* folder : {"01-12", "03-11"}) {
        const fs::path directory = input / folder;
        if (!fs::exists(directory) || !fs::is_directory(directory)) {
            throw std::runtime_error(
                "Missing capture folder: " + directory.string());
        }
        for (const auto& entry : fs::directory_iterator(directory)) {
            if (!entry.is_regular_file() || entry.path().extension() != ".csv" ||
                entry.path().filename().string().rfind(".~lock", 0) == 0) {
                continue;
            }
            files.push_back({entry.path(), entry.file_size()});
        }
    }
    std::sort(
        files.begin(),
        files.end(),
        [](const InputFile& left, const InputFile& right) {
            return left.path < right.path;
        });
    if (files.empty()) {
        throw std::runtime_error("No CSV input files found");
    }
    return files;
}

std::vector<std::vector<InputFile>> assignFilesBySize(
    std::vector<InputFile> files,
    int rank_count) {
    if (rank_count < 1) {
        throw std::runtime_error("MPI rank count must be positive");
    }
    std::stable_sort(
        files.begin(),
        files.end(),
        [](const InputFile& left, const InputFile& right) {
            return left.bytes > right.bytes;
        });

    std::vector<std::vector<InputFile>> assignments(
        static_cast<std::size_t>(rank_count));
    std::vector<std::uintmax_t> loads(static_cast<std::size_t>(rank_count), 0);
    for (const auto& file : files) {
        const auto rank = static_cast<std::size_t>(
            std::min_element(loads.begin(), loads.end()) - loads.begin());
        assignments[rank].push_back(file);
        loads[rank] += file.bytes;
    }
    return assignments;
}

std::uint64_t processFileSerial(
    const InputFile& file,
    std::uint64_t max_rows_per_file,
    LocalResult& result) {
    std::ifstream input(file.path);
    if (!input) {
        throw std::runtime_error("Cannot open input file: " + file.path.string());
    }
    std::string line;
    if (!std::getline(input, line)) {
        throw std::runtime_error("Empty CSV file: " + file.path.string());
    }

    const std::string capture = file.path.parent_path().filename().string();
    std::uint64_t rows = 0;
    while (std::getline(input, line)) {
        if (max_rows_per_file > 0 && rows >= max_rows_per_file) {
            break;
        }
        result.add(capture, parseRawFlow(line));
        ++rows;
    }
    if (rows == 0) {
        throw std::runtime_error("No data rows in " + file.path.string());
    }
    return rows;
}

struct GraphStats {
    std::unordered_set<std::string> sources;
    std::unordered_set<std::string> destinations;
    std::unordered_set<std::string> nodes;
    std::unordered_map<std::string, std::uint64_t> out_degree;
    std::unordered_map<std::string, std::uint64_t> in_degree;
    std::unordered_map<std::string, std::uint64_t> destination_flows;
    std::uint64_t edge_count = 0;
    std::uint64_t max_edge_flows = 0;
    double max_edge_packets = 0;
    double max_edge_bytes = 0;
};

void writeGraphOutput(const fs::path& output, const LocalResult& result) {
    if (output.empty()) {
        throw std::runtime_error("Output path is required");
    }
    if (fs::exists(output) || fs::exists(output.string() + ".tmp")) {
        throw std::runtime_error(
            "Output exists; choose a different output path: " + output.string());
    }
    if (!output.parent_path().empty()) {
        fs::create_directories(output.parent_path());
    }

    std::unordered_map<WindowKey, GraphStats, WindowKeyHash> graphs;
    for (const auto& entry : result.edges) {
        const auto& key = entry.first;
        const auto& edge = entry.second;
        auto& graph = graphs[key.window];
        graph.sources.insert(key.source);
        graph.destinations.insert(key.destination);
        graph.nodes.insert(key.source);
        graph.nodes.insert(key.destination);
        ++graph.out_degree[key.source];
        ++graph.in_degree[key.destination];
        graph.destination_flows[key.destination] += edge.flows;
        ++graph.edge_count;
        graph.max_edge_flows = std::max(graph.max_edge_flows, edge.flows);
        graph.max_edge_packets = std::max(graph.max_edge_packets, edge.packets);
        graph.max_edge_bytes = std::max(graph.max_edge_bytes, edge.bytes);
    }

    std::vector<WindowKey> order;
    order.reserve(result.windows.size());
    for (const auto& entry : result.windows) {
        order.push_back(entry.first);
    }
    std::sort(
        order.begin(),
        order.end(),
        [](const WindowKey& left, const WindowKey& right) {
            if (left.capture != right.capture) {
                return left.capture < right.capture;
            }
            return left.start < right.start;
        });

    const fs::path temporary = output.string() + ".tmp";
    std::ofstream file(temporary, std::ios::out | std::ios::trunc);
    if (!file) {
        throw std::runtime_error(
            "Cannot open output file: " + temporary.string());
    }
    file << "capture,window_start,label,flow_count,source_ip_count,"
            "destination_ip_count,node_count,directed_edge_count,max_out_degree,"
            "max_in_degree,max_edge_flow_count,max_edge_flow_share,"
            "max_edge_packet_share,max_edge_byte_share,max_destination_flow_count,"
            "max_destination_flow_share,total_packets,total_bytes,mean_flow_duration\n";
    file << std::setprecision(17);

    for (const auto& key : order) {
        const auto& window = result.windows.at(key);
        const auto& graph = graphs.at(key);
        std::uint64_t max_out_degree = 0;
        std::uint64_t max_in_degree = 0;
        std::uint64_t max_destination_flows = 0;
        for (const auto& entry : graph.out_degree) {
            max_out_degree = std::max(max_out_degree, entry.second);
        }
        for (const auto& entry : graph.in_degree) {
            max_in_degree = std::max(max_in_degree, entry.second);
        }
        for (const auto& entry : graph.destination_flows) {
            max_destination_flows =
                std::max(max_destination_flows, entry.second);
        }

        file << key.capture << ',' << key.start << ','
             << (window.ddos_flows > 0 ? 1 : 0) << ',' << window.flows << ','
             << graph.sources.size() << ',' << graph.destinations.size() << ','
             << graph.nodes.size() << ',' << graph.edge_count << ','
             << max_out_degree << ',' << max_in_degree << ','
             << graph.max_edge_flows << ','
             << static_cast<double>(graph.max_edge_flows) / window.flows << ','
             << (window.packets > 0
                     ? graph.max_edge_packets / window.packets
                     : 0)
             << ',' << (window.bytes > 0
                             ? graph.max_edge_bytes / window.bytes
                             : 0)
             << ',' << max_destination_flows << ','
             << static_cast<double>(max_destination_flows) / window.flows << ','
             << window.packets << ',' << window.bytes << ','
             << window.duration / window.flows << '\n';
    }
    file.close();
    if (!file) {
        throw std::runtime_error("Failed while writing graph output");
    }
    fs::rename(temporary, output);
}

void appendBenchmark(
    const fs::path& path,
    const std::string& mode,
    int mpi_ranks,
    int omp_threads_per_rank,
    const LocalResult& result,
    double wall_seconds) {
    if (!path.parent_path().empty()) {
        fs::create_directories(path.parent_path());
    }
    const std::string header =
        "mode,mpi_ranks,omp_threads_per_rank,flows,windows,unique_edges,"
        "wall_seconds,flows_per_second";
    const bool write_header = !fs::exists(path);
    if (!write_header) {
        std::ifstream existing(path);
        std::string existing_header;
        if (!std::getline(existing, existing_header) ||
            existing_header != header) {
            throw std::runtime_error(
                "Benchmark CSV has an unexpected schema: " + path.string());
        }
    }
    std::ofstream file(path, std::ios::out | std::ios::app);
    if (!file) {
        throw std::runtime_error(
            "Cannot open benchmark file: " + path.string());
    }
    if (write_header) {
        file << header << '\n';
    }
    file << mode << ',' << mpi_ranks << ',' << omp_threads_per_rank << ','
         << result.total_flows << ',' << result.windows.size() << ','
         << result.edges.size() << ',' << std::setprecision(10) << wall_seconds
         << ',' << (wall_seconds > 0 ? result.total_flows / wall_seconds : 0)
         << '\n';
    if (!file) {
        throw std::runtime_error("Failed while writing benchmark results");
    }
}

Options parseOptions(int argc, char** argv) {
    Options options;
    for (int i = 1; i < argc; ++i) {
        const std::string argument = argv[i];
        if (i + 1 >= argc) {
            throw std::runtime_error("Missing value for " + argument);
        }
        const std::string value = argv[++i];
        if (argument == "--input") {
            options.input = value;
        } else if (argument == "--output") {
            options.output = value;
        } else if (argument == "--benchmark") {
            options.benchmark = value;
        } else if (argument == "--chunk-size") {
            options.chunk_size = std::stoull(value);
        } else if (argument == "--max-rows-per-file") {
            options.max_rows_per_file = std::stoull(value);
        } else if (argument == "--threads") {
            options.threads = std::stoi(value);
        } else {
            throw std::runtime_error("Unknown option: " + argument);
        }
    }
    if (options.input.empty() || options.output.empty() ||
        options.benchmark.empty()) {
        throw std::runtime_error(
            "--input, --output, and --benchmark are required");
    }
    if (options.chunk_size == 0 || options.threads < 1) {
        throw std::runtime_error(
            "Chunk size and thread count must be positive");
    }
    return options;
}

}  // namespace graph
