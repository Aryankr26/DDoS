#include "graph_common.hpp"

#include <cuda_runtime.h>

#include <chrono>
#include <cstdio>
#include <limits>
#include <unordered_map>

namespace {

using Clock = std::chrono::steady_clock;

struct FlowRecord {
    std::uint32_t window;
    std::uint32_t source;
    std::uint32_t destination;
    std::uint32_t ddos;
    double packets;
    double bytes;
    double duration;
};

struct EdgeSlot {
    std::uint32_t state;
    std::uint32_t window;
    std::uint32_t source;
    std::uint32_t destination;
    unsigned long long flows;
    double packets;
    double bytes;
};

struct WindowSlot {
    std::uint32_t state;
    std::uint32_t window;
    unsigned long long flows;
    unsigned long long ddos_flows;
    double packets;
    double bytes;
    double duration;
};

struct EdgeOutput {
    std::uint32_t window;
    std::uint32_t source;
    std::uint32_t destination;
    unsigned long long flows;
    double packets;
    double bytes;
};

struct WindowOutput {
    std::uint32_t window;
    unsigned long long flows;
    unsigned long long ddos_flows;
    double packets;
    double bytes;
    double duration;
};

struct DeviceCounters {
    std::uint32_t edge_count;
    std::uint32_t window_count;
    std::uint32_t error_flags;
};

struct NumericEdgeKey {
    std::uint32_t window;
    std::uint32_t source;
    std::uint32_t destination;

    bool operator==(const NumericEdgeKey& other) const {
        return window == other.window && source == other.source &&
               destination == other.destination;
    }
};

struct NumericEdgeHash {
    std::size_t operator()(const NumericEdgeKey& key) const {
        std::size_t value = std::hash<std::uint32_t>{}(key.window);
        value ^= std::hash<std::uint32_t>{}(key.source) +
                 0x9e3779b9 + (value << 6) + (value >> 2);
        value ^= std::hash<std::uint32_t>{}(key.destination) +
                 0x9e3779b9 + (value << 6) + (value >> 2);
        return value;
    }
};

struct NumericEdgeStats {
    std::uint64_t flows = 0;
    double packets = 0;
    double bytes = 0;

    void add(const EdgeOutput& value) {
        flows += value.flows;
        packets += value.packets;
        bytes += value.bytes;
    }
};

struct NumericWindowStats {
    std::uint64_t flows = 0;
    std::uint64_t ddos_flows = 0;
    double packets = 0;
    double bytes = 0;
    double duration = 0;

    void add(const WindowOutput& value) {
        flows += value.flows;
        ddos_flows += value.ddos_flows;
        packets += value.packets;
        bytes += value.bytes;
        duration += value.duration;
    }
};

struct Timings {
    double csv_read_parse_seconds = 0;
    double cpu_preprocessing_seconds = 0;
    double cuda_buffer_setup_seconds = 0;
    double host_to_device_seconds = 0;
    double cuda_kernel_seconds = 0;
    double device_to_host_seconds = 0;
    double graph_finalization_seconds = 0;
};

struct MemoryTracker {
    std::size_t current_bytes = 0;
    std::size_t peak_bytes = 0;

    void allocate(std::size_t bytes) {
        if (bytes > std::numeric_limits<std::size_t>::max() - current_bytes) {
            throw std::runtime_error("Tracked GPU allocation size overflow");
        }
        current_bytes += bytes;
        peak_bytes = std::max(peak_bytes, current_bytes);
    }

    void release(std::size_t bytes) {
        current_bytes -= bytes;
    }
};

void checkCuda(cudaError_t status, const char* operation) {
    if (status != cudaSuccess) {
        throw std::runtime_error(
            std::string(operation) + " failed: " +
            cudaGetErrorString(status));
    }
}

double secondsSince(Clock::time_point start) {
    return std::chrono::duration<double>(Clock::now() - start).count();
}

template <typename T>
class DeviceBuffer {
public:
    DeviceBuffer(std::size_t count, MemoryTracker& tracker)
        : tracker_(&tracker), count_(count) {
        if (count_ == 0) {
            throw std::runtime_error("Zero-sized GPU buffer requested");
        }
        if (count_ > std::numeric_limits<std::size_t>::max() / sizeof(T)) {
            throw std::runtime_error("GPU buffer size overflow");
        }
        bytes_ = count_ * sizeof(T);
        checkCuda(cudaMalloc(reinterpret_cast<void**>(&data_), bytes_), "cudaMalloc");
        tracker_->allocate(bytes_);
    }

    DeviceBuffer(const DeviceBuffer&) = delete;
    DeviceBuffer& operator=(const DeviceBuffer&) = delete;

    ~DeviceBuffer() {
        if (data_ != nullptr) {
            const cudaError_t status = cudaFree(data_);
            if (status != cudaSuccess) {
                std::fprintf(
                    stderr,
                    "cudaFree failed during cleanup: %s\n",
                    cudaGetErrorString(status));
            }
            tracker_->release(bytes_);
        }
    }

    T* get() const { return data_; }
    std::size_t count() const { return count_; }
    std::size_t bytes() const { return bytes_; }

private:
    MemoryTracker* tracker_;
    std::size_t count_ = 0;
    std::size_t bytes_ = 0;
    T* data_ = nullptr;
};

template <typename T>
class PinnedBuffer {
public:
    explicit PinnedBuffer(std::size_t count) : count_(count) {
        if (count_ == 0) {
            throw std::runtime_error("Zero-sized pinned host buffer requested");
        }
        if (count_ > std::numeric_limits<std::size_t>::max() / sizeof(T)) {
            throw std::runtime_error("Pinned host buffer size overflow");
        }
        checkCuda(
            cudaHostAlloc(
                reinterpret_cast<void**>(&data_),
                count_ * sizeof(T),
                cudaHostAllocPortable),
            "cudaHostAlloc");
    }

    PinnedBuffer(const PinnedBuffer&) = delete;
    PinnedBuffer& operator=(const PinnedBuffer&) = delete;

    ~PinnedBuffer() {
        if (data_ != nullptr) {
            const cudaError_t status = cudaFreeHost(data_);
            if (status != cudaSuccess) {
                std::fprintf(
                    stderr,
                    "cudaFreeHost failed during cleanup: %s\n",
                    cudaGetErrorString(status));
            }
        }
    }

    T* get() const { return data_; }
    std::size_t count() const { return count_; }

private:
    std::size_t count_ = 0;
    T* data_ = nullptr;
};

class HostRegistration {
public:
    HostRegistration(void* pointer, std::size_t bytes) : pointer_(pointer) {
        checkCuda(
            cudaHostRegister(pointer_, bytes, cudaHostRegisterPortable),
            "cudaHostRegister");
    }

    HostRegistration(const HostRegistration&) = delete;
    HostRegistration& operator=(const HostRegistration&) = delete;

    ~HostRegistration() {
        if (registered_) {
            const cudaError_t status = cudaHostUnregister(pointer_);
            if (status != cudaSuccess) {
                std::fprintf(
                    stderr,
                    "cudaHostUnregister failed during cleanup: %s\n",
                    cudaGetErrorString(status));
            }
        }
    }

    void unregister() {
        if (registered_) {
            checkCuda(cudaHostUnregister(pointer_), "cudaHostUnregister");
            registered_ = false;
        }
    }

private:
    void* pointer_;
    bool registered_ = true;
};

class CudaStream {
public:
    CudaStream() {
        checkCuda(
            cudaStreamCreateWithFlags(&stream_, cudaStreamNonBlocking),
            "cudaStreamCreateWithFlags");
    }

    CudaStream(const CudaStream&) = delete;
    CudaStream& operator=(const CudaStream&) = delete;

    ~CudaStream() {
        if (stream_ != nullptr) {
            const cudaError_t status = cudaStreamDestroy(stream_);
            if (status != cudaSuccess) {
                std::fprintf(
                    stderr,
                    "cudaStreamDestroy failed during cleanup: %s\n",
                    cudaGetErrorString(status));
            }
        }
    }

    cudaStream_t get() const { return stream_; }

private:
    cudaStream_t stream_ = nullptr;
};

class CudaEventTimer {
public:
    explicit CudaEventTimer(cudaStream_t stream) : stream_(stream) {
        checkCuda(cudaEventCreate(&start_), "cudaEventCreate(start)");
        try {
            checkCuda(cudaEventCreate(&stop_), "cudaEventCreate(stop)");
        } catch (...) {
            cudaEventDestroy(start_);
            start_ = nullptr;
            throw;
        }
    }

    CudaEventTimer(const CudaEventTimer&) = delete;
    CudaEventTimer& operator=(const CudaEventTimer&) = delete;

    ~CudaEventTimer() {
        if (start_ != nullptr) {
            const cudaError_t status = cudaEventDestroy(start_);
            if (status != cudaSuccess) {
                std::fprintf(
                    stderr,
                    "cudaEventDestroy(start) failed during cleanup: %s\n",
                    cudaGetErrorString(status));
            }
        }
        if (stop_ != nullptr) {
            const cudaError_t status = cudaEventDestroy(stop_);
            if (status != cudaSuccess) {
                std::fprintf(
                    stderr,
                    "cudaEventDestroy(stop) failed during cleanup: %s\n",
                    cudaGetErrorString(status));
            }
        }
    }

    template <typename Operation>
    double measure(Operation&& operation) {
        checkCuda(cudaEventRecord(start_, stream_), "cudaEventRecord(start)");
        operation();
        checkCuda(cudaEventRecord(stop_, stream_), "cudaEventRecord(stop)");
        checkCuda(cudaEventSynchronize(stop_), "cudaEventSynchronize(stop)");
        float milliseconds = 0;
        checkCuda(
            cudaEventElapsedTime(&milliseconds, start_, stop_),
            "cudaEventElapsedTime");
        return static_cast<double>(milliseconds) / 1000.0;
    }

private:
    cudaStream_t stream_;
    cudaEvent_t start_ = nullptr;
    cudaEvent_t stop_ = nullptr;
};

__device__ std::uint64_t mixHash(std::uint64_t value) {
    value ^= value >> 30;
    value *= 0xbf58476d1ce4e5b9ULL;
    value ^= value >> 27;
    value *= 0x94d049bb133111ebULL;
    value ^= value >> 31;
    return value;
}

__device__ std::uint32_t edgeBucket(
    std::uint32_t window,
    std::uint32_t source,
    std::uint32_t destination,
    std::uint32_t mask) {
    std::uint64_t value =
        (static_cast<std::uint64_t>(window) << 32) | source;
    value ^= static_cast<std::uint64_t>(destination) *
             0x9e3779b97f4a7c15ULL;
    return static_cast<std::uint32_t>(mixHash(value)) & mask;
}

__device__ std::uint32_t windowBucket(
    std::uint32_t window,
    std::uint32_t mask) {
    return static_cast<std::uint32_t>(
               mixHash(static_cast<std::uint64_t>(window))) &
           mask;
}

__device__ bool insertEdge(
    EdgeSlot* slots,
    std::uint32_t capacity,
    const FlowRecord& flow) {
    const std::uint32_t mask = capacity - 1;
    std::uint32_t index =
        edgeBucket(flow.window, flow.source, flow.destination, mask);
    for (std::uint32_t probe = 0; probe < capacity; ++probe) {
        EdgeSlot* slot = slots + index;
        std::uint32_t state = atomicCAS(&slot->state, 0U, 1U);
        if (state == 0U) {
            slot->window = flow.window;
            slot->source = flow.source;
            slot->destination = flow.destination;
            slot->flows = 1ULL;
            slot->packets = flow.packets;
            slot->bytes = flow.bytes;
            __threadfence();
            atomicExch(&slot->state, 2U);
            return true;
        }
        if (state == 1U) {
            do {
                state = atomicAdd(&slot->state, 0U);
            } while (state == 1U);
        }
        if (state == 2U && slot->window == flow.window &&
            slot->source == flow.source &&
            slot->destination == flow.destination) {
            atomicAdd(&slot->flows, 1ULL);
            atomicAdd(&slot->packets, flow.packets);
            atomicAdd(&slot->bytes, flow.bytes);
            return true;
        }
        index = (index + 1U) & mask;
    }
    return false;
}

__device__ bool insertWindow(
    WindowSlot* slots,
    std::uint32_t capacity,
    const FlowRecord& flow) {
    const std::uint32_t mask = capacity - 1;
    std::uint32_t index = windowBucket(flow.window, mask);
    for (std::uint32_t probe = 0; probe < capacity; ++probe) {
        WindowSlot* slot = slots + index;
        std::uint32_t state = atomicCAS(&slot->state, 0U, 1U);
        if (state == 0U) {
            slot->window = flow.window;
            slot->flows = 1ULL;
            slot->ddos_flows = flow.ddos;
            slot->packets = flow.packets;
            slot->bytes = flow.bytes;
            slot->duration = flow.duration;
            __threadfence();
            atomicExch(&slot->state, 2U);
            return true;
        }
        if (state == 1U) {
            do {
                state = atomicAdd(&slot->state, 0U);
            } while (state == 1U);
        }
        if (state == 2U && slot->window == flow.window) {
            atomicAdd(&slot->flows, 1ULL);
            atomicAdd(&slot->ddos_flows, flow.ddos);
            atomicAdd(&slot->packets, flow.packets);
            atomicAdd(&slot->bytes, flow.bytes);
            atomicAdd(&slot->duration, flow.duration);
            return true;
        }
        index = (index + 1U) & mask;
    }
    return false;
}

__global__ void aggregateFlows(
    const FlowRecord* flows,
    std::uint32_t flow_count,
    EdgeSlot* edge_slots,
    std::uint32_t edge_capacity,
    WindowSlot* window_slots,
    std::uint32_t window_capacity,
    DeviceCounters* counters) {
    const std::uint32_t index =
        blockIdx.x * blockDim.x + threadIdx.x;
    if (index >= flow_count) {
        return;
    }

    const FlowRecord flow = flows[index];
    if (!insertEdge(edge_slots, edge_capacity, flow)) {
        atomicOr(&counters->error_flags, 1U);
    }
    if (!insertWindow(window_slots, window_capacity, flow)) {
        atomicOr(&counters->error_flags, 2U);
    }
}

__global__ void compactEdges(
    const EdgeSlot* slots,
    std::uint32_t slot_count,
    EdgeOutput* output,
    std::uint32_t output_capacity,
    DeviceCounters* counters) {
    const std::uint32_t index =
        blockIdx.x * blockDim.x + threadIdx.x;
    if (index >= slot_count || slots[index].state != 2U) {
        return;
    }
    const std::uint32_t output_index = atomicAdd(&counters->edge_count, 1U);
    if (output_index >= output_capacity) {
        atomicOr(&counters->error_flags, 4U);
        return;
    }
    const EdgeSlot slot = slots[index];
    output[output_index] = {
        slot.window,
        slot.source,
        slot.destination,
        slot.flows,
        slot.packets,
        slot.bytes};
}

__global__ void compactWindows(
    const WindowSlot* slots,
    std::uint32_t slot_count,
    WindowOutput* output,
    std::uint32_t output_capacity,
    DeviceCounters* counters) {
    const std::uint32_t index =
        blockIdx.x * blockDim.x + threadIdx.x;
    if (index >= slot_count || slots[index].state != 2U) {
        return;
    }
    const std::uint32_t output_index = atomicAdd(&counters->window_count, 1U);
    if (output_index >= output_capacity) {
        atomicOr(&counters->error_flags, 8U);
        return;
    }
    const WindowSlot slot = slots[index];
    output[output_index] = {
        slot.window,
        slot.flows,
        slot.ddos_flows,
        slot.packets,
        slot.bytes,
        slot.duration};
}

std::uint32_t tableCapacity(std::size_t expected_entries) {
    if (expected_entries == 0) {
        expected_entries = 1;
    }
    if (expected_entries > (std::numeric_limits<std::uint32_t>::max() / 2U)) {
        throw std::runtime_error("GPU hash table would exceed 32-bit indexing");
    }
    const std::size_t target = std::max<std::size_t>(2, expected_entries * 2);
    std::size_t capacity = 1;
    while (capacity < target) {
        capacity <<= 1;
    }
    if (capacity > std::numeric_limits<std::uint32_t>::max()) {
        throw std::runtime_error("GPU hash table capacity overflow");
    }
    return static_cast<std::uint32_t>(capacity);
}

std::uint32_t internIp(
    const std::string& ip,
    std::unordered_map<std::string, std::uint32_t>& ids,
    std::vector<std::string>& names) {
    const auto found = ids.find(ip);
    if (found != ids.end()) {
        return found->second;
    }
    if (ids.size() >= std::numeric_limits<std::uint32_t>::max()) {
        throw std::runtime_error("Too many distinct IP addresses");
    }
    const std::uint32_t id = static_cast<std::uint32_t>(ids.size());
    ids.emplace(ip, id);
    names.push_back(ip);
    return id;
}

std::uint32_t internWindow(
    const std::string& capture,
    const std::string& start,
    std::unordered_map<graph::WindowKey, std::uint32_t, graph::WindowKeyHash>&
        ids,
    std::vector<graph::WindowKey>& metadata) {
    const graph::WindowKey key{capture, start};
    const auto found = ids.find(key);
    if (found != ids.end()) {
        return found->second;
    }
    if (ids.size() >= std::numeric_limits<std::uint32_t>::max()) {
        throw std::runtime_error("Too many graph windows");
    }
    const std::uint32_t id = static_cast<std::uint32_t>(ids.size());
    ids.emplace(key, id);
    metadata.push_back(key);
    return id;
}

std::vector<graph::InputFile> findInputFilesAllowEmpty(
    const graph::fs::path& input) {
    std::vector<graph::InputFile> files;
    for (const char* folder : {"01-12", "03-11"}) {
        const graph::fs::path directory = input / folder;
        if (!graph::fs::exists(directory) ||
            !graph::fs::is_directory(directory)) {
            throw std::runtime_error(
                "Missing capture folder: " + directory.string());
        }
        for (const auto& entry : graph::fs::directory_iterator(directory)) {
            if (!entry.is_regular_file() ||
                entry.path().extension() != ".csv" ||
                entry.path().filename().string().rfind(".~lock", 0) == 0) {
                continue;
            }
            files.push_back({entry.path(), entry.file_size()});
        }
    }
    std::sort(
        files.begin(),
        files.end(),
        [](const graph::InputFile& left, const graph::InputFile& right) {
            return left.path < right.path;
        });
    return files;
}

void appendGpuBenchmark(
    const graph::fs::path& path,
    std::size_t chunk_size,
    const graph::LocalResult& result,
    const Timings& timings,
    double total_seconds,
    std::size_t peak_gpu_memory_bytes) {
    if (!path.parent_path().empty()) {
        graph::fs::create_directories(path.parent_path());
    }
    const std::string header =
        "mode,chunk_size,flows,windows,unique_edges,csv_read_parse_seconds,"
        "cpu_preprocessing_seconds,cuda_buffer_setup_seconds,"
        "host_to_device_seconds,cuda_kernel_seconds,device_to_host_seconds,"
        "graph_finalization_seconds,total_seconds,flows_per_second,"
        "peak_gpu_memory_bytes";
    const bool write_header = !graph::fs::exists(path);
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
    file << "gpu," << chunk_size << ',' << result.total_flows << ','
         << result.windows.size() << ',' << result.edges.size() << ','
         << std::setprecision(12) << timings.csv_read_parse_seconds << ','
         << timings.cpu_preprocessing_seconds << ','
         << timings.cuda_buffer_setup_seconds << ','
         << timings.host_to_device_seconds << ','
         << timings.cuda_kernel_seconds << ','
         << timings.device_to_host_seconds << ','
         << timings.graph_finalization_seconds << ',' << total_seconds << ','
         << (total_seconds > 0
                 ? static_cast<double>(result.total_flows) / total_seconds
                 : 0)
         << ',' << peak_gpu_memory_bytes << '\n';
    if (!file) {
        throw std::runtime_error("Failed while writing benchmark results");
    }
}

void processChunk(
    const std::vector<FlowRecord>& flows,
    cudaStream_t stream,
    CudaEventTimer& event_timer,
    MemoryTracker& memory,
    Timings& timings,
    std::unordered_map<NumericEdgeKey, NumericEdgeStats, NumericEdgeHash>&
        edges,
    std::unordered_map<std::uint32_t, NumericWindowStats>& windows) {
    if (flows.empty()) {
        return;
    }
    if (flows.size() > std::numeric_limits<std::uint32_t>::max()) {
        throw std::runtime_error("Chunk exceeds CUDA 32-bit flow indexing");
    }

    const std::uint32_t flow_count =
        static_cast<std::uint32_t>(flows.size());
    const std::uint32_t edge_capacity = tableCapacity(flows.size());
    const std::uint32_t window_capacity = tableCapacity(flows.size());
    const std::size_t output_window_capacity = flows.size();

    const auto setup_start = Clock::now();
    HostRegistration registered_flows(
        const_cast<FlowRecord*>(flows.data()),
        flows.size() * sizeof(FlowRecord));
    DeviceBuffer<FlowRecord> device_flows(flows.size(), memory);
    DeviceBuffer<EdgeSlot> device_edges(edge_capacity, memory);
    DeviceBuffer<WindowSlot> device_windows(window_capacity, memory);
    DeviceBuffer<EdgeOutput> device_edge_output(flows.size(), memory);
    DeviceBuffer<WindowOutput> device_window_output(
        output_window_capacity, memory);
    DeviceBuffer<DeviceCounters> device_counters(1, memory);
    PinnedBuffer<EdgeOutput> host_edge_output(flows.size());
    PinnedBuffer<WindowOutput> host_window_output(output_window_capacity);
    PinnedBuffer<DeviceCounters> host_counters(1);
    timings.cuda_buffer_setup_seconds += secondsSince(setup_start);

    timings.host_to_device_seconds += event_timer.measure([&]() {
        checkCuda(
            cudaMemcpyAsync(
                device_flows.get(),
                flows.data(),
                flows.size() * sizeof(FlowRecord),
                cudaMemcpyHostToDevice,
                stream),
            "cudaMemcpyAsync(flow records)");
    });
    registered_flows.unregister();

    const std::uint32_t edge_blocks = (edge_capacity + 255U) / 256U;
    const std::uint32_t window_blocks = (window_capacity + 255U) / 256U;
    const std::uint32_t flow_blocks = (flow_count + 255U) / 256U;
    timings.cuda_kernel_seconds += event_timer.measure([&]() {
        checkCuda(
            cudaMemsetAsync(
                device_edges.get(), 0, device_edges.bytes(), stream),
            "cudaMemsetAsync(edge table)");
        checkCuda(
            cudaMemsetAsync(
                device_windows.get(), 0, device_windows.bytes(), stream),
            "cudaMemsetAsync(window table)");
        checkCuda(
            cudaMemsetAsync(
                device_counters.get(), 0, device_counters.bytes(), stream),
            "cudaMemsetAsync(counters)");

        aggregateFlows<<<flow_blocks, 256, 0, stream>>>(
            device_flows.get(),
            flow_count,
            device_edges.get(),
            edge_capacity,
            device_windows.get(),
            window_capacity,
            device_counters.get());
        checkCuda(cudaGetLastError(), "aggregateFlows launch");

        compactEdges<<<edge_blocks, 256, 0, stream>>>(
            device_edges.get(),
            edge_capacity,
            device_edge_output.get(),
            flow_count,
            device_counters.get());
        checkCuda(cudaGetLastError(), "compactEdges launch");

        compactWindows<<<window_blocks, 256, 0, stream>>>(
            device_windows.get(),
            window_capacity,
            device_window_output.get(),
            static_cast<std::uint32_t>(output_window_capacity),
            device_counters.get());
        checkCuda(cudaGetLastError(), "compactWindows launch");
    });

    timings.device_to_host_seconds += event_timer.measure([&]() {
        checkCuda(
            cudaMemcpyAsync(
                host_counters.get(),
                device_counters.get(),
                sizeof(DeviceCounters),
                cudaMemcpyDeviceToHost,
                stream),
            "cudaMemcpyAsync(counters)");
    });
    const DeviceCounters counters = host_counters.get()[0];
    if (counters.error_flags != 0) {
        throw std::runtime_error(
            "CUDA sparse aggregation overflow, error flags=" +
            std::to_string(counters.error_flags));
    }
    if (counters.edge_count > flow_count ||
        counters.window_count > output_window_capacity) {
        throw std::runtime_error("CUDA compaction returned invalid counts");
    }

    if (counters.edge_count > 0 || counters.window_count > 0) {
        timings.device_to_host_seconds += event_timer.measure([&]() {
            if (counters.edge_count > 0) {
                checkCuda(
                    cudaMemcpyAsync(
                        host_edge_output.get(),
                        device_edge_output.get(),
                        counters.edge_count * sizeof(EdgeOutput),
                        cudaMemcpyDeviceToHost,
                        stream),
                    "cudaMemcpyAsync(edge summaries)");
            }
            if (counters.window_count > 0) {
                checkCuda(
                    cudaMemcpyAsync(
                        host_window_output.get(),
                        device_window_output.get(),
                        counters.window_count * sizeof(WindowOutput),
                        cudaMemcpyDeviceToHost,
                        stream),
                    "cudaMemcpyAsync(window summaries)");
            }
        });
    }

    const auto merge_start = Clock::now();
    for (std::uint32_t i = 0; i < counters.edge_count; ++i) {
        const EdgeOutput& value = host_edge_output.get()[i];
        edges[{value.window, value.source, value.destination}].add(value);
    }
    for (std::uint32_t i = 0; i < counters.window_count; ++i) {
        const WindowOutput& value = host_window_output.get()[i];
        windows[value.window].add(value);
    }
    timings.graph_finalization_seconds += secondsSince(merge_start);
}

void appendBenchmarkAndPrint(
    const graph::fs::path& path,
    std::size_t chunk_size,
    const graph::LocalResult& result,
    const Timings& timings,
    double total_seconds,
    std::size_t peak_gpu_memory_bytes,
    const cudaDeviceProp& properties) {
    appendGpuBenchmark(
        path,
        chunk_size,
        result,
        timings,
        total_seconds,
        peak_gpu_memory_bytes);
    std::cout << std::setprecision(10)
              << "GPU_METRICS device=\"" << properties.name
              << "\" flows=" << result.total_flows
              << " windows=" << result.windows.size()
              << " unique_edges=" << result.edges.size()
              << " csv_read_parse_seconds="
              << timings.csv_read_parse_seconds
              << " cpu_preprocessing_seconds="
              << timings.cpu_preprocessing_seconds
              << " cuda_buffer_setup_seconds="
              << timings.cuda_buffer_setup_seconds
              << " host_to_device_seconds="
              << timings.host_to_device_seconds
              << " cuda_kernel_seconds=" << timings.cuda_kernel_seconds
              << " device_to_host_seconds="
              << timings.device_to_host_seconds
              << " graph_finalization_seconds="
              << timings.graph_finalization_seconds
              << " total_seconds=" << total_seconds
              << " flows_per_second="
              << (total_seconds > 0
                      ? static_cast<double>(result.total_flows) / total_seconds
                      : 0)
              << " peak_gpu_memory_bytes=" << peak_gpu_memory_bytes << '\n';
}

int run(int argc, char** argv) {
    const graph::Options options = graph::parseOptions(argc, argv);
    if (options.chunk_size > 1000000) {
        throw std::runtime_error(
            "--chunk-size must be at most 1000000 to bound GPU workspace");
    }
    if (graph::fs::exists(options.output) ||
        graph::fs::exists(options.output.string() + ".tmp")) {
        throw std::runtime_error(
            "Output exists; choose a different --output path: " +
            options.output.string());
    }

    const auto total_start = Clock::now();
    int device_count = 0;
    checkCuda(cudaGetDeviceCount(&device_count), "cudaGetDeviceCount");
    if (device_count < 1) {
        throw std::runtime_error("No CUDA device is visible to this process");
    }
    checkCuda(cudaSetDevice(0), "cudaSetDevice");
    cudaDeviceProp properties{};
    checkCuda(
        cudaGetDeviceProperties(&properties, 0),
        "cudaGetDeviceProperties");
    if (properties.major < 6) {
        throw std::runtime_error(
            "CUDA graph aggregation requires native FP64 atomics (CC >= 6.0)");
    }
    std::cout << "CUDA_DEVICE=" << properties.name << " compute_capability="
              << properties.major << '.' << properties.minor << '\n';

    CudaStream stream;
    CudaEventTimer event_timer(stream.get());
    MemoryTracker memory;
    Timings timings;
    const auto files = findInputFilesAllowEmpty(options.input);

    std::unordered_map<std::string, std::uint32_t> ip_ids;
    std::vector<std::string> ip_names;
    std::unordered_map<
        graph::WindowKey,
        std::uint32_t,
        graph::WindowKeyHash>
        window_ids;
    std::vector<graph::WindowKey> window_metadata;
    std::unordered_map<
        NumericEdgeKey,
        NumericEdgeStats,
        NumericEdgeHash>
        numeric_edges;
    std::unordered_map<std::uint32_t, NumericWindowStats> numeric_windows;
    ip_ids.reserve(8192);
    window_ids.reserve(16384);
    numeric_edges.reserve(100000);
    numeric_windows.reserve(16384);

    std::vector<FlowRecord> chunk;
    chunk.reserve(options.chunk_size);
    std::uint64_t total_flows = 0;

    for (const auto& file : files) {
        std::ifstream input(file.path);
        if (!input) {
            throw std::runtime_error(
                "Cannot open input file: " + file.path.string());
        }
        std::string line;
        if (!std::getline(input, line)) {
            std::cout << "Skipping empty file: " << file.path.string() << '\n';
            continue;
        }
        const std::string capture =
            file.path.parent_path().filename().string();
        std::uint64_t rows_in_file = 0;
        std::uint64_t line_number = 1;
        while (options.max_rows_per_file == 0 ||
               rows_in_file < options.max_rows_per_file) {
            const auto read_start = Clock::now();
            if (!std::getline(input, line)) {
                break;
            }
            ++line_number;
            graph::RawFlow raw;
            try {
                raw = graph::parseRawFlow(line);
            } catch (const std::exception& error) {
                throw std::runtime_error(
                    file.path.string() + ":" + std::to_string(line_number) +
                    ": " + error.what());
            }
            timings.csv_read_parse_seconds += secondsSince(read_start);

            const auto preprocess_start = Clock::now();
            const std::uint32_t window = internWindow(
                capture,
                raw.window_start,
                window_ids,
                window_metadata);
            const std::uint32_t source =
                internIp(raw.source, ip_ids, ip_names);
            const std::uint32_t destination =
                internIp(raw.destination, ip_ids, ip_names);
            chunk.push_back(
                {window,
                 source,
                 destination,
                 raw.ddos ? 1U : 0U,
                 raw.packets,
                 raw.bytes,
                 raw.duration});
            timings.cpu_preprocessing_seconds +=
                secondsSince(preprocess_start);
            ++rows_in_file;
            ++total_flows;

            if (chunk.size() == options.chunk_size) {
                processChunk(
                    chunk,
                    stream.get(),
                    event_timer,
                    memory,
                    timings,
                    numeric_edges,
                    numeric_windows);
                chunk.clear();
            }
        }
        std::cout << file.path.string() << " rows=" << rows_in_file << '\n';
    }
    if (!chunk.empty()) {
        processChunk(
            chunk,
            stream.get(),
            event_timer,
            memory,
            timings,
            numeric_edges,
            numeric_windows);
        chunk.clear();
    }

    const auto finalization_start = Clock::now();
    graph::LocalResult result;
    result.total_flows = total_flows;
    result.windows.reserve(numeric_windows.size());
    result.edges.reserve(numeric_edges.size());
    std::uint64_t window_flow_sum = 0;
    std::uint64_t edge_flow_sum = 0;
    for (const auto& entry : numeric_windows) {
        if (entry.first >= window_metadata.size()) {
            throw std::runtime_error("Invalid window ID returned by CUDA");
        }
        if (entry.second.ddos_flows > entry.second.flows) {
            throw std::runtime_error("CUDA returned invalid window label counts");
        }
        window_flow_sum += entry.second.flows;
        const auto& key = window_metadata[entry.first];
        graph::WindowStats value;
        value.flows = entry.second.flows;
        value.ddos_flows = entry.second.ddos_flows;
        value.packets = entry.second.packets;
        value.bytes = entry.second.bytes;
        value.duration = entry.second.duration;
        result.windows.emplace(key, value);
    }
    for (const auto& entry : numeric_edges) {
        const auto& key = entry.first;
        if (key.window >= window_metadata.size() ||
            key.source >= ip_names.size() ||
            key.destination >= ip_names.size()) {
            throw std::runtime_error("Invalid graph ID returned by CUDA");
        }
        edge_flow_sum += entry.second.flows;
        graph::EdgeStats value;
        value.flows = entry.second.flows;
        value.packets = entry.second.packets;
        value.bytes = entry.second.bytes;
        result.edges.emplace(
            graph::EdgeKey{
                window_metadata[key.window],
                ip_names[key.source],
                ip_names[key.destination]},
            value);
    }
    if (window_flow_sum != total_flows || edge_flow_sum != total_flows) {
        throw std::runtime_error(
            "CUDA aggregation flow-count invariant failed: input=" +
            std::to_string(total_flows) + " windows=" +
            std::to_string(window_flow_sum) + " edges=" +
            std::to_string(edge_flow_sum));
    }
    graph::writeGraphOutput(options.output, result);
    timings.graph_finalization_seconds += secondsSince(finalization_start);

    const double total_seconds = secondsSince(total_start);
    appendBenchmarkAndPrint(
        options.benchmark,
        options.chunk_size,
        result,
        timings,
        total_seconds,
        memory.peak_bytes,
        properties);
    std::cout << "output=" << options.output.string() << '\n';
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    try {
        return run(argc, argv);
    } catch (const std::exception& error) {
        std::cerr << "CUDA graph benchmark failed: " << error.what() << '\n';
        return 1;
    }
}
