#include "../src/graph_features.hpp"

#include <cmath>
#include <cstdint>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <vector>

namespace {

void require(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}

void near(double actual, double expected, double tolerance, const char* message) {
    if (std::fabs(actual - expected) > tolerance) {
        throw std::runtime_error(message);
    }
}

void test_empty_window() {
    const auto result = hpcddos::compute_window({});
    require(result.flow.flow_count == 0, "empty flow count");
    require(result.graph.num_nodes == 0 && result.graph.num_edges == 0, "empty graph sizes");
    require(result.graph.graph_density == 0.0 && result.graph.src_dst_ratio == 0.0,
            "empty graph zero-denominator handling");
}

void test_repeated_and_bidirectional_edges() {
    const std::vector<hpcddos::FlowRecord> flows = {
        {1, 2, 10, 2, 100, 20, 1.0},
        {1, 2, 5, 0, 60, 0, 3.0},
        {2, 1, 4, 1, 40, 10, 2.0},
    };
    const auto result = hpcddos::compute_window(flows, true);
    require(result.flow.flow_count == 3, "flow count");
    require(result.flow.total_packets == 22 && result.flow.total_bytes == 230, "flow totals");
    require(result.flow.max_packets == 12 && result.flow.max_bytes == 120, "flow maxima");
    near(result.flow.mean_duration, 2.0, 1e-12, "mean duration");
    near(result.flow.std_duration, std::sqrt(2.0 / 3.0), 1e-12, "population duration deviation");
    require(result.graph.num_nodes == 2 && result.graph.num_edges == 2, "directed graph sizes");
    require(result.graph.unique_src == 2 && result.graph.unique_dst == 2, "unique endpoints");
    near(result.graph.avg_in_degree, 1.0, 1e-12, "mean in-degree");
    near(result.graph.avg_out_degree, 1.0, 1e-12, "mean out-degree");
    near(result.graph.std_in_degree, 0.0, 1e-12, "in-degree deviation");
    near(result.graph.graph_density, 1.0, 1e-12, "directed density");
    near(result.graph.source_entropy, 0.9182958340544896, 1e-12, "source entropy");
    near(result.graph.source_concentration, 2.0 / 3.0, 1e-12, "source concentration");
    require(result.graph.max_weighted_in_degree == 170, "maximum byte-weighted in-degree");
    require(result.graph.max_weighted_out_degree == 170, "maximum byte-weighted out-degree");
    require(result.edges.size() == 2, "repeated directed edge aggregation");
    require(result.edges[0].src == 1 && result.edges[0].dst == 2 &&
                result.edges[0].flow_count == 2 && result.edges[0].packets == 16 &&
                result.edges[0].bytes == 170,
            "forward and backward edge aggregation");
}

void test_self_loop_and_single_node() {
    const auto result = hpcddos::compute_window({{7, 7, 1, 2, 10, 20, 0.0}}, true);
    require(result.graph.num_nodes == 1 && result.graph.num_edges == 1, "self-loop graph sizes");
    require(result.graph.max_in_degree == 1 && result.graph.max_out_degree == 1,
            "self-loop degree accounting");
    require(result.graph.graph_density == 0.0, "single-node density");
    require(result.edges.size() == 1 && result.edges[0].flow_count == 1 &&
                result.edges[0].packets == 3 && result.edges[0].bytes == 30,
            "self-loop bidirectional counter merge");
}

void test_zero_traffic_and_large_counts() {
    const auto zero = hpcddos::compute_window({{1, 2, 0, 0, 0, 0, 0.0}});
    require(zero.graph.num_edges == 1, "zero-counter flow remains a communication edge");
    require(zero.graph.max_weighted_in_degree == 0, "zero-byte weighted degree");

    const auto large = hpcddos::compute_window(
        {{1, 2, std::numeric_limits<std::uint64_t>::max(), 0, 0, 0, 1.0}});
    require(large.flow.total_packets == std::numeric_limits<std::uint64_t>::max(),
            "large packet counter remains exact");
    bool overflow_seen = false;
    try {
        (void)hpcddos::compute_window({
            {1, 2, std::numeric_limits<std::uint64_t>::max(), 0, 0, 0, 1.0},
            {1, 2, 1, 0, 0, 0, 1.0},
        });
    } catch (const std::overflow_error&) {
        overflow_seen = true;
    }
    require(overflow_seen, "counter overflow must fail explicitly");
}

}  // namespace

int main() {
    try {
        test_empty_window();
        test_repeated_and_bidirectional_edges();
        test_self_loop_and_single_node();
        test_zero_traffic_and_large_counts();
        std::cout << "PASS graph feature unit tests\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "FAIL: " << error.what() << '\n';
        return 1;
    }
}
