#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

namespace hpcddos {

struct FlowRecord {
    std::uint32_t src;
    std::uint32_t dst;
    std::uint64_t fpk;
    std::uint64_t bpk;
    std::uint64_t fby;
    std::uint64_t bby;
    double duration_s;
};

struct FlowFeatures {
    std::uint64_t flow_count = 0;
    std::uint64_t total_packets = 0;
    std::uint64_t total_bytes = 0;
    double mean_packets = 0.0;
    double std_packets = 0.0;
    std::uint64_t max_packets = 0;
    double mean_bytes = 0.0;
    double std_bytes = 0.0;
    std::uint64_t max_bytes = 0;
    double mean_duration = 0.0;
    double std_duration = 0.0;
    double max_duration = 0.0;
};

struct GraphFeatures {
    std::uint64_t num_nodes = 0;
    std::uint64_t num_edges = 0;
    std::uint64_t unique_src = 0;
    std::uint64_t unique_dst = 0;
    double avg_in_degree = 0.0;
    std::uint64_t max_in_degree = 0;
    double std_in_degree = 0.0;
    double avg_out_degree = 0.0;
    std::uint64_t max_out_degree = 0;
    double std_out_degree = 0.0;
    double graph_density = 0.0;
    double source_entropy = 0.0;
    double destination_entropy = 0.0;
    double source_concentration = 0.0;
    double destination_concentration = 0.0;
    std::uint64_t max_weighted_in_degree = 0;
    std::uint64_t max_weighted_out_degree = 0;
    double src_dst_ratio = 0.0;
};

struct EdgeAggregate {
    std::uint32_t src;
    std::uint32_t dst;
    std::uint64_t flow_count;
    std::uint64_t packets;
    std::uint64_t bytes;
};

struct WindowFeatures {
    FlowFeatures flow;
    GraphFeatures graph;
    std::vector<EdgeAggregate> edges;
};

struct FeatureTimings {
    double graph_build_seconds = 0.0;
    double feature_seconds = 0.0;
};

WindowFeatures compute_window(const std::vector<FlowRecord>& flows,
                              bool retain_edges = false,
                              FeatureTimings* timings = nullptr);

const std::array<const char*, 12>& flow_feature_names();
const std::array<const char*, 18>& graph_feature_names();

}  // namespace hpcddos
