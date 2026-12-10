#include <algorithm>
#include <array>
#include <chrono>
#include <charconv>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <exception>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <sstream>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

#include <omp.h>

namespace fs = std::filesystem;
using Clock = std::chrono::steady_clock;

struct Flow {
    std::uint32_t window;
    std::uint32_t source;
    std::uint32_t destination;
    bool ddos;
    double packets;
    double bytes;
    double duration;
};

struct RawFlow {
    std::string window_start;
    std::string_view source;
    std::string_view destination;
    bool ddos;
    double packets;
    double bytes;
    double duration;
};

struct WindowMeta {
    std::string capture;
    std::string start;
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

struct EdgeKey {
    std::uint32_t window;
    std::uint32_t source;
    std::uint32_t destination;

    bool operator==(const EdgeKey& other) const {
        return window == other.window && source == other.source &&
               destination == other.destination;
    }
};

struct EdgeHash {
    std::size_t operator()(const EdgeKey& key) const {
        std::size_t value = std::hash<std::uint32_t>{}(key.window);
        value ^= std::hash<std::uint32_t>{}(key.source) +
                 0x9e3779b9 + (value << 6) + (value >> 2);
        value ^= std::hash<std::uint32_t>{}(key.destination) +
                 0x9e3779b9 + (value << 6) + (value >> 2);
        return value;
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

struct LocalAggregate {
    std::vector<WindowStats> windows;
    std::unordered_map<EdgeKey, EdgeStats, EdgeHash> edges;
};

struct GraphStats {
    std::unordered_set<std::uint32_t> sources;
    std::unordered_set<std::uint32_t> destinations;
    std::unordered_set<std::uint32_t> nodes;
    std::unordered_map<std::uint32_t, std::uint64_t> out_degree;
    std::unordered_map<std::uint32_t, std::uint64_t> in_degree;
    std::unordered_map<std::uint32_t, std::uint64_t> destination_flows;
    std::uint64_t edge_count = 0;
    std::uint64_t max_edge_flows = 0;
    double max_edge_packets = 0;
    double max_edge_bytes = 0;
};

struct Options {
    fs::path input = R"(D:\HPC)";
    fs::path output = R"(D:\HPC\derived\openmp_graph_windows.csv)";
    fs::path benchmark = R"(D:\HPC\derived\hpc_benchmark.csv)";
    std::string mode = "sequential";
    std::size_t chunk_size = 200000;
    std::uint64_t max_rows_per_file = 0;
    int threads = 6;
};

double secondsSince(Clock::time_point start) {
    return std::chrono::duration<double>(Clock::now() - start).count();
}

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

double parseNumber(std::string_view value, const std::string& field) {
    const std::string text(trim(value));
    double result = 0;
    const auto parsed = std::from_chars(
        text.data(),
        text.data() + text.size(),
        result,
        std::chars_format::general);
    if (parsed.ec != std::errc{} || parsed.ptr != text.data() + text.size() ||
        !std::isfinite(result)) {
        throw std::runtime_error("Invalid numeric value in " + field);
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
    const int second = std::stoi(std::string(timestamp.substr(17, 2)));
    if (second < 0 || second > 59) {
        throw std::runtime_error("Invalid seconds in Timestamp");
    }
    const int floored_second = second - second % 5;
    std::ostringstream start;
    start << timestamp.substr(0, 17) << std::setw(2) << std::setfill('0')
          << floored_second;
    return start.str();
}

std::uint32_t internIp(
    std::string_view value,
    std::unordered_map<std::string, std::uint32_t>& ids) {
    const std::string ip(trim(value));
    if (ip.empty()) {
        throw std::runtime_error("Encountered an empty IP address");
    }
    const auto found = ids.find(ip);
    if (found != ids.end()) {
        return found->second;
    }
    if (ids.size() >= UINT32_MAX) {
        throw std::runtime_error("Too many distinct IP addresses");
    }
    const auto id = static_cast<std::uint32_t>(ids.size());
    ids.emplace(ip, id);
    return id;
}

std::uint32_t internWindow(
    const std::string& capture,
    const std::string& start,
    std::unordered_map<std::string, std::uint32_t>& ids,
    std::vector<WindowMeta>& metadata) {
    const std::string key = capture + "|" + start;
    const auto found = ids.find(key);
    if (found != ids.end()) {
        return found->second;
    }
    if (metadata.size() >= UINT32_MAX) {
        throw std::runtime_error("Too many time windows");
    }
    const auto id = static_cast<std::uint32_t>(metadata.size());
    ids.emplace(key, id);
    metadata.push_back({capture, start});
    return id;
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

    const std::string label(trim(std::string_view(line).substr(final_comma + 1)));
    std::string normalized_label = label;
    std::transform(
        normalized_label.begin(),
        normalized_label.end(),
        normalized_label.begin(),
        [](unsigned char ch) { return static_cast<char>(std::toupper(ch)); });

    return {
        makeWindowStart(fields[7]),
        fields[2],
        fields[4],
        normalized_label != "BENIGN",
        parseNumber(fields[9], "Total Fwd Packets") +
            parseNumber(fields[10], "Total Backward Packets"),
        parseNumber(fields[11], "Total Length of Fwd Packets") +
            parseNumber(fields[12], "Total Length of Bwd Packets"),
        parseNumber(fields[8], "Flow Duration"),
    };
}

Flow internRawFlow(
    RawFlow&& raw,
    const std::string& capture,
    std::unordered_map<std::string, std::uint32_t>& ip_ids,
    std::unordered_map<std::string, std::uint32_t>& window_ids,
    std::vector<WindowMeta>& windows) {
    return {
        internWindow(capture, raw.window_start, window_ids, windows),
        internIp(raw.source, ip_ids),
        internIp(raw.destination, ip_ids),
        raw.ddos,
        raw.packets,
        raw.bytes,
        raw.duration,
    };
}

Flow parseFlow(
    const std::string& line,
    const std::string& capture,
    std::unordered_map<std::string, std::uint32_t>& ip_ids,
    std::unordered_map<std::string, std::uint32_t>& window_ids,
    std::vector<WindowMeta>& windows) {
    return internRawFlow(
        parseRawFlow(line), capture, ip_ids, window_ids, windows);
}

void parseOpenMpChunk(
    const std::vector<std::string>& lines,
    const std::string& capture,
    int thread_count,
    std::unordered_map<std::string, std::uint32_t>& ip_ids,
    std::unordered_map<std::string, std::uint32_t>& window_ids,
    std::vector<WindowMeta>& windows,
    std::vector<Flow>& flows) {
    std::vector<RawFlow> parsed(lines.size());
    std::vector<std::exception_ptr> errors(lines.size());
#pragma omp parallel for num_threads(thread_count) schedule(static)
    for (long long i = 0; i < static_cast<long long>(lines.size()); ++i) {
        try {
            parsed[static_cast<std::size_t>(i)] =
                parseRawFlow(lines[static_cast<std::size_t>(i)]);
        } catch (...) {
            errors[static_cast<std::size_t>(i)] = std::current_exception();
        }
    }
    for (const auto& error : errors) {
        if (error) {
            std::rethrow_exception(error);
        }
    }

    flows.clear();
    flows.reserve(parsed.size());
    for (auto& raw : parsed) {
        flows.push_back(internRawFlow(
            std::move(raw), capture, ip_ids, window_ids, windows));
    }
}

void processChunk(
    const std::vector<Flow>& flows,
    bool use_openmp,
    int thread_count,
    std::size_t window_count,
    std::vector<WindowStats>& global_windows,
    std::unordered_map<EdgeKey, EdgeStats, EdgeHash>& global_edges,
    double& aggregate_seconds,
    double& merge_seconds) {
    global_windows.resize(window_count);
    std::vector<LocalAggregate> locals(static_cast<std::size_t>(thread_count));
    for (auto& local : locals) {
        local.windows.assign(window_count, {});
        local.edges.reserve(flows.size() / static_cast<std::size_t>(thread_count) + 1);
    }

    const auto aggregate_start = Clock::now();
    if (use_openmp) {
#pragma omp parallel num_threads(thread_count)
        {
            auto& local = locals[static_cast<std::size_t>(omp_get_thread_num())];
#pragma omp for schedule(static)
            for (long long i = 0; i < static_cast<long long>(flows.size()); ++i) {
                const auto& flow = flows[static_cast<std::size_t>(i)];
                auto& window = local.windows[flow.window];
                ++window.flows;
                window.ddos_flows += flow.ddos;
                window.packets += flow.packets;
                window.bytes += flow.bytes;
                window.duration += flow.duration;

                auto& edge = local.edges[
                    {flow.window, flow.source, flow.destination}];
                ++edge.flows;
                edge.packets += flow.packets;
                edge.bytes += flow.bytes;
            }
        }
    } else {
        auto& local = locals.front();
        for (const auto& flow : flows) {
            auto& window = local.windows[flow.window];
            ++window.flows;
            window.ddos_flows += flow.ddos;
            window.packets += flow.packets;
            window.bytes += flow.bytes;
            window.duration += flow.duration;

            auto& edge = local.edges[
                {flow.window, flow.source, flow.destination}];
            ++edge.flows;
            edge.packets += flow.packets;
            edge.bytes += flow.bytes;
        }
    }
    aggregate_seconds += secondsSince(aggregate_start);

    const auto merge_start = Clock::now();
    for (const auto& local : locals) {
        for (std::size_t i = 0; i < local.windows.size(); ++i) {
            global_windows[i].add(local.windows[i]);
        }
        for (const auto& entry : local.edges) {
            global_edges[entry.first].add(entry.second);
        }
    }
    merge_seconds += secondsSince(merge_start);
}

std::vector<fs::path> findInputFiles(const fs::path& input) {
    std::vector<fs::path> files;
    for (const auto& folder : {"01-12", "03-11"}) {
        const fs::path directory = input / folder;
        if (!fs::exists(directory)) {
            throw std::runtime_error("Missing capture folder: " + directory.string());
        }
        for (const auto& entry : fs::directory_iterator(directory)) {
            if (!entry.is_regular_file() || entry.path().extension() != ".csv") {
                continue;
            }
            if (entry.path().filename().string().rfind(".~lock", 0) == 0) {
                continue;
            }
            files.push_back(entry.path());
        }
    }
    std::sort(files.begin(), files.end());
    if (files.empty()) {
        throw std::runtime_error("No CSV input files found");
    }
    return files;
}

void writeGraphOutput(
    const fs::path& output,
    const std::vector<WindowMeta>& windows,
    const std::vector<WindowStats>& window_stats,
    const std::unordered_map<EdgeKey, EdgeStats, EdgeHash>& edges,
    double& output_seconds) {
    const auto output_start = Clock::now();
    std::vector<GraphStats> graph_stats(windows.size());
    for (const auto& entry : edges) {
        const auto& key = entry.first;
        const auto& edge = entry.second;
        auto& graph = graph_stats[key.window];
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

    std::vector<std::uint32_t> order(windows.size());
    std::iota(order.begin(), order.end(), 0);
    std::sort(order.begin(), order.end(), [&](std::uint32_t left, std::uint32_t right) {
        if (windows[left].capture != windows[right].capture) {
            return windows[left].capture < windows[right].capture;
        }
        return windows[left].start < windows[right].start;
    });

    const fs::path temporary = output.string() + ".tmp";
    std::ofstream file(temporary, std::ios::out | std::ios::trunc);
    if (!file) {
        throw std::runtime_error("Cannot open output file: " + temporary.string());
    }
    file << "capture,window_start,label,flow_count,source_ip_count,"
            "destination_ip_count,node_count,directed_edge_count,max_out_degree,"
            "max_in_degree,max_edge_flow_count,max_edge_flow_share,"
            "max_edge_packet_share,max_edge_byte_share,max_destination_flow_count,"
            "max_destination_flow_share,total_packets,total_bytes,mean_flow_duration\n";
    file << std::setprecision(17);

    for (const auto id : order) {
        const auto& window = window_stats[id];
        const auto& graph = graph_stats[id];
        if (window.flows == 0) {
            continue;
        }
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
        file << windows[id].capture << ',' << windows[id].start << ','
             << (window.ddos_flows > 0 ? 1 : 0) << ',' << window.flows << ','
             << graph.sources.size() << ',' << graph.destinations.size() << ','
             << graph.nodes.size() << ',' << graph.edge_count << ','
             << max_out_degree << ',' << max_in_degree << ','
             << graph.max_edge_flows << ','
             << static_cast<double>(graph.max_edge_flows) / window.flows << ','
             << (window.packets > 0 ? graph.max_edge_packets / window.packets : 0)
             << ','
             << (window.bytes > 0 ? graph.max_edge_bytes / window.bytes : 0)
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
    output_seconds += secondsSince(output_start);
}

void appendBenchmark(
    const fs::path& path,
    const Options& options,
    int thread_count,
    std::uint64_t rows,
    std::size_t windows,
    std::size_t edges,
    double parse_seconds,
    double aggregate_seconds,
    double merge_seconds,
    double output_seconds,
    double total_seconds) {
    if (!path.parent_path().empty()) {
        fs::create_directories(path.parent_path());
    }
    const bool write_header = !fs::exists(path);
    std::ofstream file(
        path, std::ios::out | std::ios::app);
    if (!file) {
        throw std::runtime_error("Cannot open benchmark file: " + path.string());
    }
    if (write_header) {
        file << "mode,threads,flows,windows,unique_edges,parse_seconds,"
                "aggregate_seconds,merge_seconds,output_seconds,total_seconds,"
                "flows_per_second\n";
    }
    file << options.mode << ',' << thread_count << ',' << rows << ',' << windows
         << ',' << edges << ',' << std::setprecision(10) << parse_seconds << ','
         << aggregate_seconds << ',' << merge_seconds << ',' << output_seconds
         << ',' << total_seconds << ','
         << (total_seconds > 0 ? rows / total_seconds : 0) << '\n';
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
        } else if (argument == "--mode") {
            options.mode = value;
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
    if (options.mode != "sequential" && options.mode != "openmp") {
        throw std::runtime_error("--mode must be sequential or openmp");
    }
    if (options.chunk_size == 0 || options.threads < 1) {
        throw std::runtime_error("Chunk size and thread count must be positive");
    }
    return options;
}

int main(int argc, char** argv) {
    try {
        const Options options = parseOptions(argc, argv);
        const int thread_count =
            options.mode == "openmp" ? options.threads : 1;
        const bool use_openmp = options.mode == "openmp";
        omp_set_dynamic(0);
        omp_set_num_threads(thread_count);

        if (!fs::exists(options.input)) {
            throw std::runtime_error("Input folder does not exist");
        }
        if (!options.output.parent_path().empty()) {
            fs::create_directories(options.output.parent_path());
        }
        const fs::path temporary_output = options.output.string() + ".tmp";
        if (fs::exists(options.output) || fs::exists(temporary_output)) {
            throw std::runtime_error(
                "Output exists; choose a different --output path");
        }

        const auto total_start = Clock::now();
        auto files = findInputFiles(options.input);
        std::unordered_map<std::string, std::uint32_t> ip_ids;
        std::unordered_map<std::string, std::uint32_t> window_ids;
        ip_ids.reserve(8192);
        window_ids.reserve(16384);
        std::vector<WindowMeta> metadata;
        std::vector<WindowStats> global_windows;
        std::unordered_map<EdgeKey, EdgeStats, EdgeHash> global_edges;
        global_edges.reserve(100000);
        std::uint64_t total_rows = 0;
        double parse_seconds = 0;
        double aggregate_seconds = 0;
        double merge_seconds = 0;
        double output_seconds = 0;
        std::vector<Flow> chunk;
        chunk.reserve(options.chunk_size);
        std::vector<std::string> raw_lines;
        if (use_openmp) {
            raw_lines.reserve(options.chunk_size);
        }

        for (const auto& path : files) {
            const std::string capture = path.parent_path().filename().string();
            std::ifstream input(path);
            if (!input) {
                throw std::runtime_error("Cannot open input file: " + path.string());
            }
            std::string line;
            if (!std::getline(input, line)) {
                throw std::runtime_error("Empty CSV file: " + path.string());
            }
            std::uint64_t rows_in_file = 0;
            auto parse_start = Clock::now();
            while (std::getline(input, line)) {
                if (options.max_rows_per_file > 0 &&
                    rows_in_file >= options.max_rows_per_file) {
                    break;
                }
                if (use_openmp) {
                    raw_lines.push_back(line);
                } else {
                    chunk.push_back(
                        parseFlow(line, capture, ip_ids, window_ids, metadata));
                }
                ++rows_in_file;
                if ((use_openmp ? raw_lines.size() : chunk.size()) ==
                    options.chunk_size) {
                    if (use_openmp) {
                        parseOpenMpChunk(
                            raw_lines,
                            capture,
                            thread_count,
                            ip_ids,
                            window_ids,
                            metadata,
                            chunk);
                    }
                    parse_seconds += secondsSince(parse_start);
                    processChunk(
                        chunk,
                        use_openmp,
                        thread_count,
                        metadata.size(),
                        global_windows,
                        global_edges,
                        aggregate_seconds,
                        merge_seconds);
                    chunk.clear();
                    raw_lines.clear();
                    parse_start = Clock::now();
                }
            }
            if (use_openmp && !raw_lines.empty()) {
                parseOpenMpChunk(
                    raw_lines,
                    capture,
                    thread_count,
                    ip_ids,
                    window_ids,
                    metadata,
                    chunk);
            }
            parse_seconds += secondsSince(parse_start);
            if (!chunk.empty()) {
                processChunk(
                    chunk,
                    use_openmp,
                    thread_count,
                    metadata.size(),
                    global_windows,
                    global_edges,
                    aggregate_seconds,
                    merge_seconds);
                chunk.clear();
            }
            raw_lines.clear();
            total_rows += rows_in_file;
            std::cout << path.string() << " rows=" << rows_in_file << '\n';
        }

        writeGraphOutput(
            options.output,
            metadata,
            global_windows,
            global_edges,
            output_seconds);
        const double total_seconds = secondsSince(total_start);
        appendBenchmark(
            options.benchmark,
            options,
            thread_count,
            total_rows,
            metadata.size(),
            global_edges.size(),
            parse_seconds,
            aggregate_seconds,
            merge_seconds,
            output_seconds,
            total_seconds);
        std::cout << "mode=" << options.mode << " threads=" << thread_count
                  << " flows=" << total_rows << " windows=" << metadata.size()
                  << " unique_edges=" << global_edges.size()
                  << " total_seconds=" << total_seconds
                  << " flows_per_second="
                  << total_rows / total_seconds << '\n';
        std::cout << "output=" << options.output.string() << '\n';
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "error: " << error.what() << '\n';
        return 1;
    }
}
