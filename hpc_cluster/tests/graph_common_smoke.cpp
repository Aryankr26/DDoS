#include "../src/graph_common.hpp"

int main(int argc, char** argv) {
    try {
        const graph::Options options = graph::parseOptions(argc, argv);
        const auto files = graph::findInputFiles(options.input);
        graph::LocalResult result;
        for (const auto& file : files) {
            graph::processFileSerial(
                file, options.max_rows_per_file, result);
        }
        graph::writeGraphOutput(options.output, result);
        std::cout << "flows=" << result.total_flows
                  << " windows=" << result.windows.size()
                  << " unique_edges=" << result.edges.size() << '\n';
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "error: " << error.what() << '\n';
        return 1;
    }
}
