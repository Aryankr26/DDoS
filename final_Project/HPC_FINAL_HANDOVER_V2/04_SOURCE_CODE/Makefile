CXX ?= g++
MPICXX ?= mpicxx
BUILD_DIR ?= build
CPPFLAGS ?=
CXXFLAGS ?= -O3 -std=c++17 -Wall -Wextra -Wpedantic -fopenmp
LDFLAGS ?= -fopenmp
WINDOWS_LIBS ?=

ENGINE_SOURCES = src/graph_features.cpp src/graph_processor.cpp
TEST_SOURCES = src/graph_features.cpp tests/test_graph_features.cpp

.PHONY: all test mpi clean

all: $(BUILD_DIR)/graph_processor

$(BUILD_DIR):
	mkdir -p $(BUILD_DIR)

$(BUILD_DIR)/graph_processor: $(ENGINE_SOURCES) src/graph_features.hpp | $(BUILD_DIR)
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) $(ENGINE_SOURCES) $(LDFLAGS) $(WINDOWS_LIBS) -o $@

$(BUILD_DIR)/test_graph_features: $(TEST_SOURCES) src/graph_features.hpp | $(BUILD_DIR)
	$(CXX) $(CPPFLAGS) $(CXXFLAGS) src/graph_features.cpp tests/test_graph_features.cpp $(LDFLAGS) $(WINDOWS_LIBS) -o $@

test: $(BUILD_DIR)/test_graph_features
	$(BUILD_DIR)/test_graph_features

mpi: | $(BUILD_DIR)
	$(MPICXX) $(CPPFLAGS) $(CXXFLAGS) -DHPC_USE_MPI $(ENGINE_SOURCES) $(LDFLAGS) -o $(BUILD_DIR)/graph_processor_mpi

clean:
	rm -rf $(BUILD_DIR)
