#include "graph_features.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <exception>
#include <mutex>
#include <numeric>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

#ifdef _OPENMP
#include <omp.h>
#endif

#ifdef HPC_USE_MPI
#include <mpi.h>
#endif

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <psapi.h>
#endif

namespace fs = std::filesystem;
using Clock = std::chrono::steady_clock;

namespace {

constexpr std::array<char, 8> kMagic = {'H', 'P', 'C', 'F', 'L', 'O', 'W', '1'};
constexpr std::uint32_t kFormatVersion = 1;
constexpr std::uint32_t kRecordSize = 48;
constexpr std::uint64_t kHeaderSize = 32;

struct BinaryHeader {
    char magic[8];
    std::uint32_t version;
    std::uint32_t record_size;
    std::uint64_t record_count;
    char reserved[8];
};
static_assert(sizeof(BinaryHeader) == kHeaderSize, "Unexpected binary header padding");
static_assert(sizeof(hpcddos::FlowRecord) == kRecordSize, "Unexpected flow record padding");

struct WindowMeta {
    std::uint64_t index = 0;
    std::string uid;
    std::string dataset;
    std::string capture_id;
    std::string split;
    std::uint64_t window_id = 0;
    std::uint64_t start_epoch = 0;
    std::uint64_t end_epoch = 0;
    std::string start_utc;
    std::string end_utc;
    std::uint64_t offset = 0;
    std::uint64_t flow_count = 0;
    bool valid = false;
    int label = 0;
};

struct WindowTiming {
    double input_seconds = 0.0;
    double graph_build_seconds = 0.0;
    double feature_seconds = 0.0;
};

struct WorkerResult {
    std::vector<std::string> lines;
    std::vector<WindowTiming> timings;
    std::uint64_t flows = 0;
    std::uint64_t windows = 0;
    double wall_seconds = 0.0;
    double input_worker_seconds = 0.0;
    double graph_worker_seconds = 0.0;
    double feature_worker_seconds = 0.0;
};

struct Arguments {
    std::string mode = "sequential";
    fs::path input;
    fs::path manifest;
    fs::path output;
    fs::path benchmark;
    fs::path edge_export_dir;
    int threads = 1;
    std::string schedule = "static";
    int schedule_chunk = 1;
};

std::vector<std::string> parse_csv_line(const std::string& line) {
    std::vector<std::string> fields;
    std::string field;
    bool quoted = false;
    for (std::size_t i = 0; i < line.size(); ++i) {
        const char ch = line[i];
        if (ch == '"') {
            if (quoted && i + 1 < line.size() && line[i + 1] == '"') {
                field.push_back('"');
                ++i;
            } else {
                quoted = !quoted;
            }
        } else if (ch == ',' && !quoted) {
            fields.push_back(field);
            field.clear();
        } else {
            field.push_back(ch);
        }
    }
    if (quoted) {
        throw std::runtime_error("Malformed CSV: unmatched quote");
    }
    fields.push_back(field);
    return fields;
}

std::uint64_t parse_u64(const std::string& value, const char* field) {
    try {
        std::size_t used = 0;
        const unsigned long long parsed = std::stoull(value, &used);
        if (used != value.size()) {
            throw std::invalid_argument("trailing data");
        }
        return static_cast<std::uint64_t>(parsed);
    } catch (const std::exception&) {
        throw std::runtime_error(std::string("Invalid unsigned integer in manifest field ") + field);
    }
}

std::unordered_map<std::string, std::size_t> read_manifest_header(std::ifstream& input) {
    std::string line;
    if (!std::getline(input, line)) {
        throw std::runtime_error("Window manifest is empty");
    }
    if (!line.empty() && line.back() == '\r') {
        line.pop_back();
    }
    const auto columns = parse_csv_line(line);
    std::unordered_map<std::string, std::size_t> indexes;
    for (std::size_t i = 0; i < columns.size(); ++i) {
        indexes.emplace(columns[i], i);
    }
    for (const char* required : {"window_index", "window_uid", "dataset", "capture_id", "split",
                                 "window_id", "window_start_epoch_s", "window_end_epoch_s",
                                 "window_start_utc", "window_end_utc", "flow_offset", "flow_count",
                                 "valid", "label"}) {
        if (indexes.find(required) == indexes.end()) {
            throw std::runtime_error(std::string("Manifest missing field ") + required);
        }
    }
    return indexes;
}

std::vector<WindowMeta> load_manifest(const fs::path& path) {
    std::ifstream input(path);
    if (!input) {
        throw std::runtime_error("Unable to open manifest: " + path.string());
    }
    const auto indexes = read_manifest_header(input);
    std::vector<WindowMeta> windows;
    std::unordered_map<std::string, bool> uids;
    std::string line;
    std::uint64_t expected_index = 0;
    std::uint64_t previous_offset_end = 0;
    while (std::getline(input, line)) {
        if (!line.empty() && line.back() == '\r') {
            line.pop_back();
        }
        if (line.empty()) {
            continue;
        }
        const auto fields = parse_csv_line(line);
        const auto get = [&fields, &indexes](const char* name) -> const std::string& {
            const std::size_t index = indexes.at(name);
            if (index >= fields.size()) {
                throw std::runtime_error(std::string("Malformed manifest row for ") + name);
            }
            return fields[index];
        };
        WindowMeta meta;
        meta.index = parse_u64(get("window_index"), "window_index");
        if (meta.index != expected_index++) {
            throw std::runtime_error("Manifest window_index is not contiguous and zero-based");
        }
        meta.uid = get("window_uid");
        if (!uids.emplace(meta.uid, true).second) {
            throw std::runtime_error("Duplicate window_uid in manifest: " + meta.uid);
        }
        meta.dataset = get("dataset");
        meta.capture_id = get("capture_id");
        meta.split = get("split");
        meta.window_id = parse_u64(get("window_id"), "window_id");
        meta.start_epoch = parse_u64(get("window_start_epoch_s"), "window_start_epoch_s");
        meta.end_epoch = parse_u64(get("window_end_epoch_s"), "window_end_epoch_s");
        meta.start_utc = get("window_start_utc");
        meta.end_utc = get("window_end_utc");
        meta.offset = parse_u64(get("flow_offset"), "flow_offset");
        meta.flow_count = parse_u64(get("flow_count"), "flow_count");
        const std::uint64_t valid = parse_u64(get("valid"), "valid");
        const std::uint64_t label = parse_u64(get("label"), "label");
        if (valid > 1 || label > 1) {
            throw std::runtime_error("Manifest valid/label must be binary");
        }
        meta.valid = valid == 1;
        meta.label = static_cast<int>(label);
        if (meta.end_epoch != meta.start_epoch + 5 || meta.start_epoch != meta.window_id * 5) {
            throw std::runtime_error("Manifest has an inconsistent five-second window boundary");
        }
        if (meta.offset != previous_offset_end) {
            throw std::runtime_error("Manifest flow offsets are not contiguous");
        }
        previous_offset_end = meta.offset + meta.flow_count;
        windows.push_back(std::move(meta));
    }
    return windows;
}

std::uint64_t validate_binary(const fs::path& path, const std::vector<WindowMeta>& windows) {
    std::ifstream input(path, std::ios::binary);
    if (!input) {
        throw std::runtime_error("Unable to open binary input: " + path.string());
    }
    BinaryHeader header{};
    input.read(reinterpret_cast<char*>(&header), sizeof(header));
    if (input.gcount() != static_cast<std::streamsize>(sizeof(header))) {
        throw std::runtime_error("Binary flow input header is truncated");
    }
    if (std::memcmp(header.magic, kMagic.data(), kMagic.size()) != 0 ||
        header.version != kFormatVersion || header.record_size != kRecordSize) {
        throw std::runtime_error("Unsupported binary flow input format");
    }
    std::uint64_t expected_count = 0;
    for (const auto& window : windows) {
        if (window.flow_count > std::numeric_limits<std::uint64_t>::max() - expected_count) {
            throw std::overflow_error("Manifest flow count overflow");
        }
        expected_count += window.flow_count;
    }
    if (header.record_count != expected_count) {
        throw std::runtime_error("Binary record count disagrees with window manifest");
    }
    if (expected_count > (std::numeric_limits<std::uint64_t>::max() - kHeaderSize) / kRecordSize) {
        throw std::overflow_error("Binary record count overflows byte offsets");
    }
    const auto expected_bytes = kHeaderSize + expected_count * kRecordSize;
    std::error_code ec;
    const auto actual_bytes = fs::file_size(path, ec);
    if (ec || actual_bytes != expected_bytes) {
        throw std::runtime_error("Binary input length disagrees with header record count");
    }
    const std::uint16_t endian_marker = 1;
    if (*reinterpret_cast<const unsigned char*>(&endian_marker) != 1) {
        throw std::runtime_error("This binary input format requires a little-endian host");
    }
    return header.record_count;
}

std::string feature_header() {
    std::ostringstream out;
    out << "window_index,window_uid,dataset,capture_id,split,window_start_epoch_s,"
           "window_end_epoch_s,window_start_utc,window_end_utc,valid,label";
    for (const char* name : hpcddos::flow_feature_names()) {
        out << ',' << name;
    }
    for (const char* name : hpcddos::graph_feature_names()) {
        out << ',' << name;
    }
    return out.str();
}

void append_double(std::ostringstream& out, double value) {
    if (!std::isfinite(value)) {
        throw std::runtime_error("Feature computation produced a non-finite value");
    }
    out << std::setprecision(17) << value;
}

std::string serialize_row(const WindowMeta& meta, const hpcddos::WindowFeatures& features) {
    std::ostringstream out;
    out << meta.index << ',' << meta.uid << ',' << meta.dataset << ',' << meta.capture_id << ','
        << meta.split << ',' << meta.start_epoch << ',' << meta.end_epoch << ',' << meta.start_utc
        << ',' << meta.end_utc << ',' << (meta.valid ? 1 : 0) << ',' << meta.label;
    const auto& flow = features.flow;
    out << ',' << flow.flow_count << ',' << flow.total_packets << ',' << flow.total_bytes << ',';
    append_double(out, flow.mean_packets);
    out << ',';
    append_double(out, flow.std_packets);
    out << ',' << flow.max_packets << ',';
    append_double(out, flow.mean_bytes);
    out << ',';
    append_double(out, flow.std_bytes);
    out << ',' << flow.max_bytes << ',';
    append_double(out, flow.mean_duration);
    out << ',';
    append_double(out, flow.std_duration);
    out << ',';
    append_double(out, flow.max_duration);

    const auto& graph = features.graph;
    out << ',' << graph.num_nodes << ',' << graph.num_edges << ',' << graph.unique_src << ','
        << graph.unique_dst << ',';
    append_double(out, graph.avg_in_degree);
    out << ',' << graph.max_in_degree << ',';
    append_double(out, graph.std_in_degree);
    out << ',';
    append_double(out, graph.avg_out_degree);
    out << ',' << graph.max_out_degree << ',';
    append_double(out, graph.std_out_degree);
    out << ',';
    append_double(out, graph.graph_density);
    out << ',';
    append_double(out, graph.source_entropy);
    out << ',';
    append_double(out, graph.destination_entropy);
    out << ',';
    append_double(out, graph.source_concentration);
    out << ',';
    append_double(out, graph.destination_concentration);
    out << ',' << graph.max_weighted_in_degree << ',' << graph.max_weighted_out_degree << ',';
    append_double(out, graph.src_dst_ratio);
    return out.str();
}

Arguments parse_arguments(int argc, char** argv) {
    Arguments args;
    for (int i = 1; i < argc; ++i) {
        const std::string raw = argv[i];
        std::string option = raw;
        std::string inline_val;
        bool has_inline = false;
        if (raw.rfind("--", 0) == 0) {
            const std::size_t eq = raw.find('=');
            if (eq != std::string::npos) {
                option = raw.substr(0, eq);
                inline_val = raw.substr(eq + 1);
                has_inline = true;
            }
        }
        const auto value = [&]() -> std::string {
            if (has_inline) {
                if (inline_val.empty()) {
                    throw std::runtime_error("Empty value after " + option + "=");
                }
                return inline_val;
            }
            if (i + 1 >= argc) {
                throw std::runtime_error("Missing value after " + option);
            }
            return argv[++i];
        };
        if (option == "--mode") args.mode = value();
        else if (option == "--input") args.input = value();
        else if (option == "--manifest") args.manifest = value();
        else if (option == "--output") args.output = value();
        else if (option == "--benchmark") args.benchmark = value();
        else if (option == "--edge-export-dir") args.edge_export_dir = value();
        else if (option == "--threads") args.threads = std::stoi(value());
        else if (option == "--schedule") args.schedule = value();
        else if (option == "--schedule-chunk") args.schedule_chunk = std::stoi(value());
        else if (option == "--help") {
            std::cout << "Usage: graph_processor --mode sequential|openmp|mpi|hybrid "
                         "--input FILE --manifest FILE --output FILE "
                         "[--threads N] [--schedule static|dynamic|guided] "
                         "[--benchmark FILE] [--edge-export-dir DIR]\n";
            std::exit(0);
        } else {
            throw std::runtime_error("Unknown option: " + raw);
        }
    }
    if (args.input.empty() || args.manifest.empty() || args.output.empty()) {
        throw std::runtime_error("--input, --manifest, and --output are required");
    }
    if (args.threads < 1 || args.schedule_chunk < 1) {
        throw std::runtime_error("--threads and --schedule-chunk must be >= 1");
    }
    if (args.schedule != "static" && args.schedule != "dynamic" && args.schedule != "guided") {
        throw std::runtime_error("--schedule must be static, dynamic, or guided");
    }
    if (args.mode != "sequential" && args.mode != "openmp" && args.mode != "mpi" && args.mode != "hybrid") {
        throw std::runtime_error("--mode must be sequential, openmp, mpi, or hybrid");
    }
#ifndef HPC_USE_MPI
    if (args.mode == "mpi" || args.mode == "hybrid") {
        throw std::runtime_error("This executable was built without MPI support");
    }
#endif
    if (args.mode == "sequential" || args.mode == "mpi") {
        args.threads = 1;
    }
    return args;
}

std::vector<std::size_t> valid_indices(const std::vector<WindowMeta>& windows) {
    std::vector<std::size_t> indices;
    indices.reserve(windows.size());
    for (std::size_t i = 0; i < windows.size(); ++i) {
        if (windows[i].valid) {
            indices.push_back(i);
        }
    }
    return indices;
}

WorkerResult process_indices(const fs::path& input_path,
                             const std::vector<WindowMeta>& windows,
                             const std::vector<std::size_t>& indices,
                             int threads,
                             const std::string& schedule,
                             int schedule_chunk) {
    WorkerResult result;
    result.lines.resize(windows.size());
    result.timings.resize(windows.size());
    for (const std::size_t index : indices) {
        result.flows += windows[index].flow_count;
        ++result.windows;
    }

    const auto wall_start = Clock::now();
#ifdef _OPENMP
    omp_set_dynamic(0);
    omp_set_num_threads(threads);
    omp_sched_t selected_schedule = omp_sched_static;
    if (schedule == "dynamic") selected_schedule = omp_sched_dynamic;
    else if (schedule == "guided") selected_schedule = omp_sched_guided;
    omp_set_schedule(selected_schedule, schedule_chunk);
#else
    (void)schedule;
    (void)schedule_chunk;
    if (threads != 1) {
        throw std::runtime_error("OpenMP threads requested but executable lacks OpenMP");
    }
#endif

    std::mutex failure_mutex;
    std::exception_ptr failure;
    std::atomic<bool> failed{false};
    const auto capture_failure = [&failure_mutex, &failure, &failed](std::exception_ptr error) {
        std::lock_guard<std::mutex> lock(failure_mutex);
        if (!failure) failure = std::move(error);
        failed.store(true);
    };

#ifdef _OPENMP
#pragma omp parallel
#endif
    {
        std::ifstream input(input_path, std::ios::binary);
        bool worker_ready = static_cast<bool>(input);
        BinaryHeader header{};
        if (worker_ready) {
            input.read(reinterpret_cast<char*>(&header), sizeof(header));
            worker_ready = input.gcount() == static_cast<std::streamsize>(sizeof(header)) &&
                           std::memcmp(header.magic, kMagic.data(), kMagic.size()) == 0;
        }
        if (!worker_ready) {
            capture_failure(std::make_exception_ptr(
                std::runtime_error("Worker could not open or validate the binary input")));
        }

#ifdef _OPENMP
#pragma omp for schedule(runtime)
#endif
        for (std::int64_t task = 0; task < static_cast<std::int64_t>(indices.size()); ++task) {
            if (!worker_ready || failed.load()) continue;
            try {
                const std::size_t index = indices[static_cast<std::size_t>(task)];
                const WindowMeta& meta = windows[index];
                if (meta.offset > (std::numeric_limits<std::uint64_t>::max() - kHeaderSize) / kRecordSize ||
                    meta.flow_count > static_cast<std::uint64_t>(
                                          std::numeric_limits<std::size_t>::max() / sizeof(hpcddos::FlowRecord)) ||
                    meta.flow_count > static_cast<std::uint64_t>(
                                          std::numeric_limits<std::streamsize>::max() / kRecordSize)) {
                    throw std::overflow_error("Window binary offset exceeds address or stream limits");
                }
                const std::uint64_t byte_offset = kHeaderSize + meta.offset * kRecordSize;
                if (byte_offset > static_cast<std::uint64_t>(std::numeric_limits<std::streamoff>::max())) {
                    throw std::overflow_error("Window offset exceeds stream limits");
                }
                const auto read_start = Clock::now();
                input.clear();
                input.seekg(static_cast<std::streamoff>(byte_offset), std::ios::beg);
                if (!input) throw std::runtime_error("Seek failed for window " + meta.uid);
                std::vector<hpcddos::FlowRecord> flows(static_cast<std::size_t>(meta.flow_count));
                if (!flows.empty()) {
                    const auto byte_count =
                        static_cast<std::streamsize>(flows.size() * sizeof(hpcddos::FlowRecord));
                    input.read(reinterpret_cast<char*>(flows.data()), byte_count);
                    if (input.gcount() != byte_count) {
                        throw std::runtime_error("Short flow read for window " + meta.uid);
                    }
                }
                const auto compute_start = Clock::now();
                hpcddos::FeatureTimings feature_timings;
                const hpcddos::WindowFeatures features =
                    hpcddos::compute_window(flows, false, &feature_timings);
                result.lines[index] = serialize_row(meta, features);
                result.timings[index].input_seconds =
                    std::chrono::duration<double>(compute_start - read_start).count();
                result.timings[index].graph_build_seconds = feature_timings.graph_build_seconds;
                result.timings[index].feature_seconds = feature_timings.feature_seconds;
            } catch (...) {
                capture_failure(std::current_exception());
            }
        }
    }
    if (failure) std::rethrow_exception(failure);
    result.wall_seconds = std::chrono::duration<double>(Clock::now() - wall_start).count();
    for (const std::size_t index : indices) {
        result.input_worker_seconds += result.timings[index].input_seconds;
        result.graph_worker_seconds += result.timings[index].graph_build_seconds;
        result.feature_worker_seconds += result.timings[index].feature_seconds;
    }
    return result;
}

void export_edges(const Arguments& args, const std::vector<WindowMeta>& windows) {
    if (args.edge_export_dir.empty()) return;
    fs::create_directories(args.edge_export_dir);
    std::array<const WindowMeta*, 2> selected = {nullptr, nullptr};
    for (const auto& window : windows) {
        if (!window.valid) continue;
        if (window.label == 0 && selected[0] == nullptr) selected[0] = &window;
        if (window.label == 1 && selected[1] == nullptr) selected[1] = &window;
        if (selected[0] != nullptr && selected[1] != nullptr) break;
    }
    for (std::size_t type = 0; type < selected.size(); ++type) {
        if (selected[type] == nullptr) continue;
        const WindowMeta& meta = *selected[type];
        std::ifstream input(args.input, std::ios::binary);
        if (!input) throw std::runtime_error("Unable to open input for graph edge export");
        BinaryHeader header{};
        input.read(reinterpret_cast<char*>(&header), sizeof(header));
        if (input.gcount() != static_cast<std::streamsize>(sizeof(header))) {
            throw std::runtime_error("Unable to read input header for graph edge export");
        }
        input.seekg(static_cast<std::streamoff>(kHeaderSize + meta.offset * kRecordSize), std::ios::beg);
        std::vector<hpcddos::FlowRecord> flows(static_cast<std::size_t>(meta.flow_count));
        if (!flows.empty()) {
            input.read(reinterpret_cast<char*>(flows.data()),
                       static_cast<std::streamsize>(flows.size() * sizeof(hpcddos::FlowRecord)));
            if (input.gcount() != static_cast<std::streamsize>(flows.size() * sizeof(hpcddos::FlowRecord))) {
                throw std::runtime_error("Short read for representative edge export");
            }
        }
        const auto features = hpcddos::compute_window(flows, true);
        std::vector<std::uint32_t> node_ids;
        node_ids.reserve(features.graph.num_nodes);
        for (const auto& flow : flows) {
            node_ids.push_back(flow.src);
            node_ids.push_back(flow.dst);
        }
        std::sort(node_ids.begin(), node_ids.end());
        node_ids.erase(std::unique(node_ids.begin(), node_ids.end()), node_ids.end());
        std::unordered_map<std::uint32_t, std::string> anonymized;
        for (std::size_t i = 0; i < node_ids.size(); ++i) {
            anonymized.emplace(node_ids[i], "node_" + std::to_string(i + 1));
        }
        const std::string category = meta.label == 0 ? "benign" : "ddos";
        std::string safe_uid = meta.uid;
        std::replace(safe_uid.begin(), safe_uid.end(), ':', '_');
        const fs::path path = args.edge_export_dir / (category + "_" + safe_uid + ".csv");
        std::ofstream output(path);
        if (!output) throw std::runtime_error("Unable to create edge export: " + path.string());
        output << "window_uid,dataset,capture_id,window_id,label,src_node,dst_node,flow_count,packets,bytes\n";
        for (const auto& edge : features.edges) {
            output << meta.uid << ',' << meta.dataset << ',' << meta.capture_id << ',' << meta.window_id
                   << ',' << meta.label << ',' << anonymized.at(edge.src) << ',' << anonymized.at(edge.dst)
                   << ',' << edge.flow_count << ',' << edge.packets << ',' << edge.bytes << '\n';
        }
    }
}

std::uint64_t peak_rss_bytes() {
#ifdef _WIN32
    PROCESS_MEMORY_COUNTERS counters{};
    counters.cb = sizeof(counters);
    if (GetProcessMemoryInfo(GetCurrentProcess(), &counters, sizeof(counters))) {
        return static_cast<std::uint64_t>(counters.PeakWorkingSetSize);
    }
    return 0;
#else
    std::ifstream status("/proc/self/status");
    std::string key;
    std::uint64_t value = 0;
    std::string unit;
    while (status >> key) {
        if (key == "VmHWM:") {
            status >> value >> unit;
            return value * 1024;
        }
        std::getline(status, unit);
    }
    return 0;
#endif
}

std::uint64_t invalid_flow_count(const std::vector<WindowMeta>& windows) {
    std::uint64_t count = 0;
    for (const auto& window : windows) {
        if (!window.valid) count += window.flow_count;
    }
    return count;
}

void write_single_output(const fs::path& path,
                         const std::vector<WindowMeta>& windows,
                         const WorkerResult& result) {
    std::ofstream output(path);
    if (!output) throw std::runtime_error("Unable to create feature output: " + path.string());
    output << feature_header() << '\n';
    for (const std::size_t i : valid_indices(windows)) {
        if (result.lines[i].empty()) throw std::runtime_error("Missing processed window output");
        output << result.lines[i] << '\n';
    }
}

void append_benchmark(const fs::path& path,
                      const Arguments& args,
                      const std::vector<WindowMeta>& windows,
                      std::uint64_t input_record_count,
                      const WorkerResult& worker,
                      double output_seconds,
                      double total_seconds,
                      int ranks,
                      double mpi_comm_seconds,
                      double max_rank_wall_seconds,
                      std::uint64_t peak_rss) {
    if (path.empty()) return;
    const bool exists = fs::exists(path);
    std::ofstream output(path, std::ios::app);
    if (!output) throw std::runtime_error("Unable to append benchmark row: " + path.string());
    if (!exists || fs::file_size(path) == 0) {
        output << "mode,ranks,threads,schedule,all_windows,valid_windows,invalid_windows,"
                  "eligible_flows,all_input_flows,read_worker_seconds,graph_build_worker_seconds,"
                  "feature_worker_seconds,processing_wall_seconds,mpi_communication_seconds,"
                  "max_rank_wall_seconds,output_write_seconds,total_wall_seconds,flows_per_second,"
                  "windows_per_second,peak_rss_bytes,phase_measurement_scope\n";
    }
    const std::uint64_t processed_flows = worker.flows;
    const std::uint64_t valid_windows_count = worker.windows;
    output << args.mode << ',' << ranks << ',' << args.threads << ',' << args.schedule << ','
           << windows.size() << ',' << valid_windows_count << ',' << (windows.size() - valid_windows_count)
           << ',' << processed_flows << ',' << input_record_count << ','
           << std::setprecision(10) << worker.input_worker_seconds << ','
           << worker.graph_worker_seconds << ',' << worker.feature_worker_seconds << ','
           << worker.wall_seconds << ',' << mpi_comm_seconds << ',' << max_rank_wall_seconds << ','
           << output_seconds << ',' << total_seconds << ','
           << (total_seconds > 0 ? static_cast<double>(processed_flows) / total_seconds : 0.0) << ','
           << (total_seconds > 0 ? static_cast<double>(valid_windows_count) / total_seconds : 0.0) << ','
           << peak_rss << ','
           << (args.threads > 1 || ranks > 1 ? "worker_sums_plus_elapsed_wall" : "elapsed_wall")
           << '\n';
}

#ifdef HPC_USE_MPI
void write_rank_part(const fs::path& path,
                     const std::vector<WindowMeta>& windows,
                     const WorkerResult& worker,
                     const std::vector<std::size_t>& indices) {
    std::ofstream output(path);
    if (!output) throw std::runtime_error("Unable to create rank part: " + path.string());
    output << feature_header() << '\n';
    for (const std::size_t i : indices) {
        if (worker.lines[i].empty()) throw std::runtime_error("Rank is missing a window result");
        output << worker.lines[i] << '\n';
    }
    (void)windows;
}

std::vector<std::size_t> assign_by_flow_count(const std::vector<WindowMeta>& windows,
                                               int ranks,
                                               std::vector<std::uint64_t>& flow_loads,
                                               std::vector<std::uint64_t>& window_loads) {
    std::vector<std::size_t> tasks = valid_indices(windows);
    std::stable_sort(tasks.begin(), tasks.end(), [&windows](std::size_t left, std::size_t right) {
        if (windows[left].flow_count != windows[right].flow_count) {
            return windows[left].flow_count > windows[right].flow_count;
        }
        return left < right;
    });
    std::vector<std::size_t> owner(windows.size(), std::numeric_limits<std::size_t>::max());
    flow_loads.assign(static_cast<std::size_t>(ranks), 0);
    window_loads.assign(static_cast<std::size_t>(ranks), 0);
    for (const std::size_t index : tasks) {
        const auto rank = static_cast<std::size_t>(
            std::min_element(flow_loads.begin(), flow_loads.end()) - flow_loads.begin());
        owner[index] = rank;
        flow_loads[rank] += windows[index].flow_count;
        ++window_loads[rank];
    }
    return owner;
}
void merge_rank_parts(const fs::path& output_path, int ranks, std::uint64_t expected_rows) {
    std::vector<std::pair<std::uint64_t, std::string>> lines;
    lines.reserve(static_cast<std::size_t>(expected_rows));
    for (int rank = 0; rank < ranks; ++rank) {
        const fs::path part = output_path.string() + ".rank" + std::to_string(rank) + ".part";
        std::ifstream input(part);
        if (!input) throw std::runtime_error("Missing rank feature part: " + part.string());
        std::string line;
        if (!std::getline(input, line)) throw std::runtime_error("Empty rank part: " + part.string());
        while (std::getline(input, line)) {
            const std::size_t comma = line.find(',');
            if (comma == std::string::npos) throw std::runtime_error("Malformed feature row in rank part");
            const auto index = parse_u64(line.substr(0, comma), "window_index");
            lines.emplace_back(index, std::move(line));
        }
    }
    if (lines.size() != expected_rows) {
        throw std::runtime_error("MPI output row count mismatch while merging rank parts");
    }
    std::sort(lines.begin(), lines.end(), [](const auto& left, const auto& right) {
        return left.first < right.first;
    });
    for (std::size_t i = 1; i < lines.size(); ++i) {
        if (lines[i - 1].first == lines[i].first) {
            throw std::runtime_error("Duplicate window result across MPI ranks");
        }
    }
    std::ofstream output(output_path);
    if (!output) throw std::runtime_error("Unable to create merged MPI output");
    output << feature_header() << '\n';
    for (const auto& row : lines) output << row.second << '\n';
    for (int rank = 0; rank < ranks; ++rank) {
        std::error_code ec;
        fs::remove(output_path.string() + ".rank" + std::to_string(rank) + ".part", ec);
    }
}

#endif

#ifdef HPC_USE_MPI
int run_mpi(int argc, char** argv) {
    int provided = 0;
    MPI_Init_thread(&argc, &argv, MPI_THREAD_FUNNELED, &provided);
    if (provided < MPI_THREAD_FUNNELED) {
        std::cerr << "MPI implementation did not provide MPI_THREAD_FUNNELED\n";
        MPI_Abort(MPI_COMM_WORLD, 2);
    }
    int rank = 0;
    int ranks = 1;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    MPI_Comm_size(MPI_COMM_WORLD, &ranks);
    try {
        const double total_start = MPI_Wtime();
        Arguments args = parse_arguments(argc, argv);
        const std::vector<WindowMeta> windows = load_manifest(args.manifest);
        const std::uint64_t input_records = validate_binary(args.input, windows);
        std::vector<std::uint64_t> rank_flow_loads;
        std::vector<std::uint64_t> rank_window_loads;
        const std::vector<std::size_t> owner =
            assign_by_flow_count(windows, ranks, rank_flow_loads, rank_window_loads);
        std::vector<std::size_t> tasks;
        for (std::size_t i = 0; i < owner.size(); ++i) {
            if (owner[i] == static_cast<std::size_t>(rank)) tasks.push_back(i);
        }

        double local_communication = 0.0;
        double phase_start = MPI_Wtime();
        MPI_Barrier(MPI_COMM_WORLD);
        local_communication += MPI_Wtime() - phase_start;
        const double process_start = MPI_Wtime();
        WorkerResult worker = process_indices(args.input, windows, tasks, args.threads,
                                              args.schedule, args.schedule_chunk);
        const double local_process_wall = MPI_Wtime() - process_start;

        const fs::path part = args.output.string() + ".rank" + std::to_string(rank) + ".part";
        const double write_start = MPI_Wtime();
        write_rank_part(part, windows, worker, tasks);
        const double local_part_write = MPI_Wtime() - write_start;
        phase_start = MPI_Wtime();
        MPI_Barrier(MPI_COMM_WORLD);
        local_communication += MPI_Wtime() - phase_start;

        double max_process_wall = 0.0;
        double max_part_write = 0.0;
        double max_read_worker = 0.0;
        double max_graph_worker = 0.0;
        double max_feature_worker = 0.0;
        double max_communication = 0.0;
        unsigned long long local_peak_rss = static_cast<unsigned long long>(peak_rss_bytes());
        unsigned long long max_peak_rss = 0;
        phase_start = MPI_Wtime();
        MPI_Reduce(&local_process_wall, &max_process_wall, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);
        MPI_Reduce(&local_part_write, &max_part_write, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);
        MPI_Reduce(&worker.input_worker_seconds, &max_read_worker, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);
        MPI_Reduce(&worker.graph_worker_seconds, &max_graph_worker, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);
        MPI_Reduce(&worker.feature_worker_seconds, &max_feature_worker, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);
        MPI_Reduce(&local_peak_rss, &max_peak_rss, 1, MPI_UNSIGNED_LONG_LONG, MPI_MAX, 0, MPI_COMM_WORLD);
        local_communication += MPI_Wtime() - phase_start;
        MPI_Reduce(&local_communication, &max_communication, 1, MPI_DOUBLE, MPI_MAX, 0, MPI_COMM_WORLD);

        double merge_seconds = 0.0;
        if (rank == 0) {
            const auto valid_count = static_cast<std::uint64_t>(valid_indices(windows).size());
            const double merge_start = MPI_Wtime();
            merge_rank_parts(args.output, ranks, valid_count);
            merge_seconds = MPI_Wtime() - merge_start;
            export_edges(args, windows);
            const double total_seconds = MPI_Wtime() - total_start;
            WorkerResult aggregate;
            aggregate.flows = std::accumulate(rank_flow_loads.begin(), rank_flow_loads.end(), std::uint64_t{0});
            aggregate.windows = std::accumulate(rank_window_loads.begin(), rank_window_loads.end(), std::uint64_t{0});
            aggregate.wall_seconds = max_process_wall;
            aggregate.input_worker_seconds = max_read_worker;
            aggregate.graph_worker_seconds = max_graph_worker;
            aggregate.feature_worker_seconds = max_feature_worker;
            const double output_seconds = max_part_write + merge_seconds;
            append_benchmark(args.benchmark, args, windows, input_records, aggregate,
                             output_seconds, total_seconds, ranks, max_communication, max_process_wall,
                             static_cast<std::uint64_t>(max_peak_rss));
            const fs::path workload_path = args.output.string() + ".rank_workload.csv";
            std::ofstream workload(workload_path);
            workload << "rank,eligible_flows,eligible_windows\n";
            for (int r = 0; r < ranks; ++r) {
                workload << r << ',' << rank_flow_loads[static_cast<std::size_t>(r)] << ','
                         << rank_window_loads[static_cast<std::size_t>(r)] << '\n';
            }
            std::cout << "MPI_RESULT mode=" << args.mode << " ranks=" << ranks
                      << " threads=" << args.threads << " windows=" << valid_count
                      << " flows=" << aggregate.flows << " max_rank_wall_seconds="
                      << max_process_wall << " output=" << args.output.string() << '\n';
        }
        MPI_Barrier(MPI_COMM_WORLD);
        MPI_Finalize();
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "rank " << rank << " ERROR: " << error.what() << '\n';
        MPI_Abort(MPI_COMM_WORLD, 1);
        return 1;
    }
}
#endif

int run_local(int argc, char** argv) {
    const auto total_start = Clock::now();
    const Arguments args = parse_arguments(argc, argv);
    const auto manifest_start = Clock::now();
    const std::vector<WindowMeta> windows = load_manifest(args.manifest);
    const std::uint64_t input_records = validate_binary(args.input, windows);
    const double manifest_seconds = std::chrono::duration<double>(Clock::now() - manifest_start).count();
    const auto tasks = valid_indices(windows);
    WorkerResult worker = process_indices(args.input, windows, tasks, args.threads,
                                          args.schedule, args.schedule_chunk);
    const auto output_start = Clock::now();
    write_single_output(args.output, windows, worker);
    const double output_seconds = std::chrono::duration<double>(Clock::now() - output_start).count();
    const auto edge_start = Clock::now();
    export_edges(args, windows);
    const double edge_seconds = std::chrono::duration<double>(Clock::now() - edge_start).count();
    const double total_seconds = std::chrono::duration<double>(Clock::now() - total_start).count();
    append_benchmark(args.benchmark, args, windows, input_records, worker, output_seconds,
                     total_seconds, 1, 0.0, worker.wall_seconds, peak_rss_bytes());

    std::cout << "RUN_RESULT mode=" << args.mode << " threads=" << args.threads
              << " schedule=" << args.schedule << " all_windows=" << windows.size()
              << " valid_windows=" << worker.windows << " invalid_windows="
              << (windows.size() - worker.windows) << " eligible_flows=" << worker.flows
              << " all_input_flows=" << input_records << " manifest_seconds=" << manifest_seconds
              << " input_read_worker_seconds=" << worker.input_worker_seconds
              << " graph_build_worker_seconds=" << worker.graph_worker_seconds
              << " feature_extraction_worker_seconds=" << worker.feature_worker_seconds
              << " processing_wall_seconds=" << worker.wall_seconds
              << " output_write_seconds=" << output_seconds
              << " edge_export_seconds=" << edge_seconds
              << " total_wall_seconds=" << total_seconds
              << " flows_per_second="
              << (total_seconds > 0.0 ? static_cast<double>(worker.flows) / total_seconds : 0.0)
              << " windows_per_second="
              << (total_seconds > 0.0 ? static_cast<double>(worker.windows) / total_seconds : 0.0)
              << " skipped_invalid_flows=" << invalid_flow_count(windows)
              << " peak_rss_bytes=" << peak_rss_bytes() << " output=" << args.output.string() << '\n';
    return 0;
}

#ifdef HPC_USE_MPI
std::string detect_requested_mode(int argc, char** argv) {
    std::string mode = "sequential";
    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        if (arg == "--mode" && i + 1 < argc) {
            mode = argv[++i];
        } else if (arg.rfind("--mode=", 0) == 0) {
            mode = arg.substr(7);
        }
    }
    return mode;
}
#endif

}  // namespace

int main(int argc, char** argv) {
#ifdef HPC_USE_MPI
    const std::string requested_mode = detect_requested_mode(argc, argv);
    if (requested_mode == "mpi" || requested_mode == "hybrid") {
        return run_mpi(argc, argv);
    }
#endif
    try {
        return run_local(argc, argv);
    } catch (const std::exception& error) {
        std::cerr << "ERROR: " << error.what() << '\n';
        return 1;
    }
}
