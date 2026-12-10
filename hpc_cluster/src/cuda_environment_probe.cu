#include <cuda_runtime.h>

#include <cstdio>

__global__ void probeKernel(int* result) {
    if (blockIdx.x == 0 && threadIdx.x == 0) {
        *result = 73;
    }
}

bool checkCuda(cudaError_t status, const char* operation) {
    if (status == cudaSuccess) {
        return true;
    }
    std::fprintf(
        stderr, "%s failed: %s\n", operation, cudaGetErrorString(status));
    return false;
}

int main() {
    int device_count = 0;
    if (!checkCuda(cudaGetDeviceCount(&device_count), "cudaGetDeviceCount")) {
        return 1;
    }
    if (device_count < 1) {
        std::fprintf(stderr, "No CUDA device is visible to this job\n");
        return 1;
    }

    int device = 0;
    if (!checkCuda(cudaGetDevice(&device), "cudaGetDevice")) {
        return 1;
    }
    cudaDeviceProp properties{};
    if (!checkCuda(
            cudaGetDeviceProperties(&properties, device),
            "cudaGetDeviceProperties")) {
        return 1;
    }
    std::printf(
        "CUDA_DEVICE=%s compute_capability=%d.%d memory_bytes=%zu\n",
        properties.name,
        properties.major,
        properties.minor,
        properties.totalGlobalMem);

    int* device_result = nullptr;
    if (!checkCuda(cudaMalloc(&device_result, sizeof(int)), "cudaMalloc")) {
        return 1;
    }
    probeKernel<<<1, 1>>>(device_result);
    if (!checkCuda(cudaGetLastError(), "kernel launch") ||
        !checkCuda(cudaDeviceSynchronize(), "cudaDeviceSynchronize")) {
        cudaFree(device_result);
        return 1;
    }

    int host_result = 0;
    const bool copied = checkCuda(
        cudaMemcpy(
            &host_result,
            device_result,
            sizeof(host_result),
            cudaMemcpyDeviceToHost),
        "cudaMemcpy");
    const bool freed = checkCuda(cudaFree(device_result), "cudaFree");
    if (!copied || !freed) {
        return 1;
    }
    if (host_result != 73) {
        std::fprintf(stderr, "Unexpected kernel result: %d\n", host_result);
        return 1;
    }
    std::printf("CUDA_KERNEL_RESULT=%d\n", host_result);
    return 0;
}
