#include "graph_features.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <limits>
#include <stdexcept>
#include <unordered_map>
#include <unordered_set>

namespace hpcddos {
namespace {

struct Welford {
    std::uint64_t count = 0;
    long double mean = 0.0L;
    long double m2 = 0.0L;

    void add(long double value) {
        ++count;
        const long double delta = value - mean;
        mean += delta / static_cast<long double>(count);
        const long double delta_after = value - mean;
        m2 += delta * delta_after;
    }

    double population_stddev() const {
        if (count == 0) {
            return 0.0;
        }
        return static_cast<double>(std::sqrt(std::max(0.0L, m2 / count)));
    }
};

std::uint64_t checked_add(std::uint64_t left, std::uint64_t right, const char* field) {
    if (right > std::numeric_limits<std::uint64_t>::max() - left) {
        throw std::overflow_error(std::string("uint64 overflow while accumulating ") + field);
    }
    return left + right;
}

struct EdgeKey {
    std::uint32_t src;
    std::uint32_t dst;

    bool operator==(const EdgeKey& other) const noexcept {
        return src == other.src && dst == other.dst;
    }
};

struct EdgeKeyHash {
    std::size_t operator()(const EdgeKey& edge) const noexcept {
        const std::uint64_t packed =
            (static_cast<std::uint64_t>(edge.src) << 32U) | static_cast<std::uint64_t>(edge.dst);
        return std::hash<std::uint64_t>{}(packed);
    }
};

struct MutableEdge {
    std::uint64_t flow_count = 0;
    std::uint64_t packets = 0;
    std::uint64_t bytes = 0;
};

struct NodeDegree {
    std::uint64_t in_degree = 0;
    std::uint64_t out_degree = 0;
    std::uint64_t weighted_in = 0;
    std::uint64_t weighted_out = 0;
};

double entropy_bits(const std::unordered_map<std::uint32_t, std::uint64_t>& counts,
                    std::uint64_t total) {
    if (total == 0) {
        return 0.0;
    }
    long double entropy = 0.0L;
    for (const auto& entry : counts) {
        const long double probability =
            static_cast<long double>(entry.second) / static_cast<long double>(total);
        entropy -= probability * std::log2(probability);
    }
    return static_cast<double>(entropy);
}

void add_edge(std::unordered_map<EdgeKey, MutableEdge, EdgeKeyHash>& edges,
              std::uint32_t src,
              std::uint32_t dst,
              std::uint64_t flow_count,
              std::uint64_t packets,
              std::uint64_t bytes) {
    MutableEdge& edge = edges[EdgeKey{src, dst}];
    edge.flow_count = checked_add(edge.flow_count, flow_count, "edge flow count");
    edge.packets = checked_add(edge.packets, packets, "edge packets");
    edge.bytes = checked_add(edge.bytes, bytes, "edge bytes");
}

}  // namespace

WindowFeatures compute_window(const std::vector<FlowRecord>& flows,
                              bool retain_edges,
                              FeatureTimings* timings) {
    WindowFeatures result;
    const auto graph_build_start = std::chrono::steady_clock::now();
    Welford packet_stats;
    Welford byte_stats;
    Welford duration_stats;
    std::unordered_map<std::uint32_t, std::uint64_t> source_counts;
    std::unordered_map<std::uint32_t, std::uint64_t> destination_counts;
    std::unordered_set<std::uint32_t> nodes;
    std::unordered_map<EdgeKey, MutableEdge, EdgeKeyHash> edges;
    edges.reserve(flows.size() * 2U + 1U);
    source_counts.reserve(flows.size());
    destination_counts.reserve(flows.size());
    nodes.reserve(flows.size() * 2U + 1U);

    for (const FlowRecord& flow : flows) {
        if (!std::isfinite(flow.duration_s) || flow.duration_s < 0.0) {
            throw std::invalid_argument("flow duration must be finite and nonnegative");
        }
        const std::uint64_t packets = checked_add(flow.fpk, flow.bpk, "per-flow packets");
        const std::uint64_t bytes = checked_add(flow.fby, flow.bby, "per-flow bytes");
        result.flow.flow_count = checked_add(result.flow.flow_count, 1, "flow count");
        result.flow.total_packets = checked_add(result.flow.total_packets, packets, "total packets");
        result.flow.total_bytes = checked_add(result.flow.total_bytes, bytes, "total bytes");
        result.flow.max_packets = std::max(result.flow.max_packets, packets);
        result.flow.max_bytes = std::max(result.flow.max_bytes, bytes);
        result.flow.max_duration = std::max(result.flow.max_duration, flow.duration_s);
        packet_stats.add(static_cast<long double>(packets));
        byte_stats.add(static_cast<long double>(bytes));
        duration_stats.add(static_cast<long double>(flow.duration_s));

        source_counts[flow.src] = checked_add(source_counts[flow.src], 1, "source flow count");
        destination_counts[flow.dst] =
            checked_add(destination_counts[flow.dst], 1, "destination flow count");
        nodes.insert(flow.src);
        nodes.insert(flow.dst);

        // A flow record is initiated src->dst. Backward counters describe dst->src
        // traffic, not additional packets on the forward directed edge.
        add_edge(edges, flow.src, flow.dst, 1, flow.fpk, flow.fby);
        if (flow.bpk != 0 || flow.bby != 0) {
            add_edge(edges, flow.dst, flow.src, 0, flow.bpk, flow.bby);
        }
    }

    const auto feature_start = std::chrono::steady_clock::now();
    if (timings != nullptr) {
        timings->graph_build_seconds =
            std::chrono::duration<double>(feature_start - graph_build_start).count();
    }
    if (flows.empty()) {
        return result;
    }

    result.flow.mean_packets = static_cast<double>(packet_stats.mean);
    result.flow.std_packets = packet_stats.population_stddev();
    result.flow.mean_bytes = static_cast<double>(byte_stats.mean);
    result.flow.std_bytes = byte_stats.population_stddev();
    result.flow.mean_duration = static_cast<double>(duration_stats.mean);
    result.flow.std_duration = duration_stats.population_stddev();

    result.graph.num_nodes = static_cast<std::uint64_t>(nodes.size());
    result.graph.num_edges = static_cast<std::uint64_t>(edges.size());
    result.graph.unique_src = static_cast<std::uint64_t>(source_counts.size());
    result.graph.unique_dst = static_cast<std::uint64_t>(destination_counts.size());
    result.graph.source_entropy = entropy_bits(source_counts, result.flow.flow_count);
    result.graph.destination_entropy = entropy_bits(destination_counts, result.flow.flow_count);
    const auto most_common_source =
        std::max_element(source_counts.begin(), source_counts.end(),
                         [](const auto& left, const auto& right) { return left.second < right.second; });
    const auto most_common_destination =
        std::max_element(destination_counts.begin(), destination_counts.end(),
                         [](const auto& left, const auto& right) { return left.second < right.second; });
    result.graph.source_concentration =
        static_cast<double>(most_common_source->second) / static_cast<double>(result.flow.flow_count);
    result.graph.destination_concentration =
        static_cast<double>(most_common_destination->second) / static_cast<double>(result.flow.flow_count);
    result.graph.src_dst_ratio =
        result.graph.unique_dst == 0
            ? 0.0
            : static_cast<double>(result.graph.unique_src) /
                  static_cast<double>(result.graph.unique_dst);

    std::unordered_map<std::uint32_t, NodeDegree> degrees;
    degrees.reserve(nodes.size());
    for (std::uint32_t node : nodes) {
        degrees.emplace(node, NodeDegree{});
    }
    std::uint64_t non_self_edges = 0;
    for (const auto& entry : edges) {
        const EdgeKey& key = entry.first;
        const MutableEdge& edge = entry.second;
        NodeDegree& source = degrees.at(key.src);
        NodeDegree& destination = degrees.at(key.dst);
        source.out_degree = checked_add(source.out_degree, 1, "out-degree");
        destination.in_degree = checked_add(destination.in_degree, 1, "in-degree");
        source.weighted_out = checked_add(source.weighted_out, edge.bytes, "weighted out-degree");
        destination.weighted_in =
            checked_add(destination.weighted_in, edge.bytes, "weighted in-degree");
        if (key.src != key.dst) {
            ++non_self_edges;
        }
    }

    Welford in_degree_stats;
    Welford out_degree_stats;
    std::uint64_t in_degree_sum = 0;
    std::uint64_t out_degree_sum = 0;
    for (const auto& entry : degrees) {
        const NodeDegree& degree = entry.second;
        in_degree_sum = checked_add(in_degree_sum, degree.in_degree, "degree sum");
        out_degree_sum = checked_add(out_degree_sum, degree.out_degree, "degree sum");
        result.graph.max_in_degree = std::max(result.graph.max_in_degree, degree.in_degree);
        result.graph.max_out_degree = std::max(result.graph.max_out_degree, degree.out_degree);
        result.graph.max_weighted_in_degree =
            std::max(result.graph.max_weighted_in_degree, degree.weighted_in);
        result.graph.max_weighted_out_degree =
            std::max(result.graph.max_weighted_out_degree, degree.weighted_out);
        in_degree_stats.add(static_cast<long double>(degree.in_degree));
        out_degree_stats.add(static_cast<long double>(degree.out_degree));
    }

    const long double node_count = static_cast<long double>(result.graph.num_nodes);
    result.graph.avg_in_degree = static_cast<double>(in_degree_sum / node_count);
    result.graph.avg_out_degree = static_cast<double>(out_degree_sum / node_count);
    result.graph.std_in_degree = in_degree_stats.population_stddev();
    result.graph.std_out_degree = out_degree_stats.population_stddev();
    if (result.graph.num_nodes > 1) {
        const long double possible_edges =
            node_count * static_cast<long double>(result.graph.num_nodes - 1);
        result.graph.graph_density = static_cast<double>(
            static_cast<long double>(non_self_edges) / possible_edges);
    }

    if (retain_edges) {
        result.edges.reserve(edges.size());
        for (const auto& entry : edges) {
            result.edges.push_back(EdgeAggregate{
                entry.first.src,
                entry.first.dst,
                entry.second.flow_count,
                entry.second.packets,
                entry.second.bytes,
            });
        }
        std::sort(result.edges.begin(), result.edges.end(),
                  [](const EdgeAggregate& left, const EdgeAggregate& right) {
                      return left.src < right.src || (left.src == right.src && left.dst < right.dst);
                  });
    }
    if (timings != nullptr) {
        timings->feature_seconds =
            std::chrono::duration<double>(std::chrono::steady_clock::now() - feature_start).count();
    }
    return result;
}

const std::array<const char*, 12>& flow_feature_names() {
    static const std::array<const char*, 12> names = {
        "flow_count", "total_packets", "total_bytes", "mean_packets", "std_packets", "max_packets",
        "mean_bytes", "std_bytes", "max_bytes", "mean_duration", "std_duration", "max_duration",
    };
    return names;
}

const std::array<const char*, 18>& graph_feature_names() {
    static const std::array<const char*, 18> names = {
        "num_nodes", "num_edges", "unique_src", "unique_dst", "avg_in_degree", "max_in_degree",
        "std_in_degree", "avg_out_degree", "max_out_degree", "std_out_degree", "graph_density",
        "source_entropy", "destination_entropy", "source_concentration", "destination_concentration",
        "max_weighted_in_degree", "max_weighted_out_degree", "src_dst_ratio",
    };
    return names;
}

}  // namespace hpcddos
