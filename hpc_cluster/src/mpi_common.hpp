#pragma once

#include "graph_common.hpp"

#include <mpi.h>

#include <climits>
#include <cstring>
#include <type_traits>

namespace graph_mpi {

template <typename T>
void appendPod(std::vector<char>& buffer, const T& value) {
    static_assert(std::is_trivially_copyable<T>::value);
    const auto* bytes = reinterpret_cast<const char*>(&value);
    buffer.insert(buffer.end(), bytes, bytes + sizeof(T));
}

void appendString(std::vector<char>& buffer, const std::string& value) {
    appendPod(buffer, static_cast<std::uint64_t>(value.size()));
    buffer.insert(buffer.end(), value.begin(), value.end());
}

std::vector<char> serialize(const graph::LocalResult& result) {
    std::vector<char> buffer;
    appendPod(buffer, result.total_flows);
    appendPod(buffer, static_cast<std::uint64_t>(result.windows.size()));
    for (const auto& entry : result.windows) {
        appendString(buffer, entry.first.capture);
        appendString(buffer, entry.first.start);
        appendPod(buffer, entry.second.flows);
        appendPod(buffer, entry.second.ddos_flows);
        appendPod(buffer, entry.second.packets);
        appendPod(buffer, entry.second.bytes);
        appendPod(buffer, entry.second.duration);
    }
    appendPod(buffer, static_cast<std::uint64_t>(result.edges.size()));
    for (const auto& entry : result.edges) {
        appendString(buffer, entry.first.window.capture);
        appendString(buffer, entry.first.window.start);
        appendString(buffer, entry.first.source);
        appendString(buffer, entry.first.destination);
        appendPod(buffer, entry.second.flows);
        appendPod(buffer, entry.second.packets);
        appendPod(buffer, entry.second.bytes);
    }
    return buffer;
}

class Cursor {
public:
    Cursor(const char* data, std::size_t size) : data_(data), size_(size) {}

    template <typename T>
    T readPod() {
        static_assert(std::is_trivially_copyable<T>::value);
        if (position_ > size_ || size_ - position_ < sizeof(T)) {
            throw std::runtime_error("Truncated MPI aggregate payload");
        }
        T value;
        std::memcpy(&value, data_ + position_, sizeof(T));
        position_ += sizeof(T);
        return value;
    }

    std::string readString() {
        const std::uint64_t length = readPod<std::uint64_t>();
        if (position_ > size_ || length > size_ - position_) {
            throw std::runtime_error("Invalid string in MPI aggregate payload");
        }
        std::string value(data_ + position_, static_cast<std::size_t>(length));
        position_ += static_cast<std::size_t>(length);
        return value;
    }

    bool finished() const { return position_ == size_; }

private:
    const char* data_;
    std::size_t size_;
    std::size_t position_ = 0;
};

void mergePayload(
    const char* data,
    std::size_t size,
    graph::LocalResult& result) {
    Cursor cursor(data, size);
    result.total_flows += cursor.readPod<std::uint64_t>();

    const auto window_count = cursor.readPod<std::uint64_t>();
    for (std::uint64_t i = 0; i < window_count; ++i) {
        graph::WindowKey key{cursor.readString(), cursor.readString()};
        graph::WindowStats value;
        value.flows = cursor.readPod<std::uint64_t>();
        value.ddos_flows = cursor.readPod<std::uint64_t>();
        value.packets = cursor.readPod<double>();
        value.bytes = cursor.readPod<double>();
        value.duration = cursor.readPod<double>();
        result.windows[key].add(value);
    }

    const auto edge_count = cursor.readPod<std::uint64_t>();
    for (std::uint64_t i = 0; i < edge_count; ++i) {
        graph::EdgeKey key{
            {cursor.readString(), cursor.readString()},
            cursor.readString(),
            cursor.readString()};
        graph::EdgeStats value;
        value.flows = cursor.readPod<std::uint64_t>();
        value.packets = cursor.readPod<double>();
        value.bytes = cursor.readPod<double>();
        result.edges[key].add(value);
    }
    if (!cursor.finished()) {
        throw std::runtime_error("Unexpected bytes in MPI aggregate payload");
    }
}

void checkMpi(int status, const char* operation) {
    if (status != MPI_SUCCESS) {
        throw std::runtime_error(std::string("MPI call failed: ") + operation);
    }
}

void gatherResults(
    const graph::LocalResult& local,
    int rank,
    int rank_count,
    graph::LocalResult& root_result) {
    const std::vector<char> payload = serialize(local);
    if (payload.size() > static_cast<std::size_t>(INT_MAX)) {
        throw std::runtime_error(
            "Rank aggregate exceeds MPI_Gatherv's int count limit");
    }
    const int payload_size = static_cast<int>(payload.size());
    std::vector<int> receive_counts;
    if (rank == 0) {
        receive_counts.resize(static_cast<std::size_t>(rank_count));
    }
    checkMpi(
        MPI_Gather(
            &payload_size,
            1,
            MPI_INT,
            rank == 0 ? receive_counts.data() : nullptr,
            1,
            MPI_INT,
            0,
            MPI_COMM_WORLD),
        "MPI_Gather(payload sizes)");

    std::vector<int> displacements;
    std::vector<char> gathered;
    if (rank == 0) {
        displacements.resize(static_cast<std::size_t>(rank_count));
        std::int64_t total_bytes = 0;
        for (int i = 0; i < rank_count; ++i) {
            if (total_bytes > INT_MAX) {
                MPI_Abort(MPI_COMM_WORLD, 2);
                throw std::runtime_error(
                    "Combined aggregates exceed MPI_Gatherv's int limit");
            }
            displacements[static_cast<std::size_t>(i)] =
                static_cast<int>(total_bytes);
            total_bytes += receive_counts[static_cast<std::size_t>(i)];
        }
        if (total_bytes > INT_MAX) {
            MPI_Abort(MPI_COMM_WORLD, 2);
            throw std::runtime_error(
                "Combined aggregates exceed MPI_Gatherv's int limit");
        }
        gathered.resize(static_cast<std::size_t>(total_bytes));
    }
    checkMpi(
        MPI_Gatherv(
            payload.data(),
            payload_size,
            MPI_BYTE,
            rank == 0 ? gathered.data() : nullptr,
            rank == 0 ? receive_counts.data() : nullptr,
            rank == 0 ? displacements.data() : nullptr,
            MPI_BYTE,
            0,
            MPI_COMM_WORLD),
        "MPI_Gatherv(aggregates)");

    if (rank == 0) {
        for (int i = 0; i < rank_count; ++i) {
            const auto offset =
                static_cast<std::size_t>(displacements[static_cast<std::size_t>(i)]);
            const auto length =
                static_cast<std::size_t>(receive_counts[static_cast<std::size_t>(i)]);
            mergePayload(gathered.data() + offset, length, root_result);
        }
    }
}

}  // namespace graph_mpi
