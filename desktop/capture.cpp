// Convert and scale on the adapter that owns the output. The NV12 transfer also
// works when the encoder belongs to another adapter on a hybrid laptop.
#define NOMINMAX
#include <d3d11.h>
#include <dxgi1_2.h>
#include <d3dcompiler.h>
#include <wrl/client.h>
#include <cstring>
#include <new>
using Microsoft::WRL::ComPtr;

namespace {
// Each thread writes two rows of four luma samples and two interleaved UV pairs.
// Match the limited-range BT.601 matrix used by the software path.
static const char convert[] = R"(
Texture2D<float4> desktop : register(t0);
SamplerState linearClamp : register(s0);
RWByteAddressBuffer nv12 : register(u0);
cbuffer Size : register(b0) { uint width; uint height; uint stride; };
float3 pixel(uint x, uint y) {
    return desktop.SampleLevel(linearClamp, (float2(x,y)+0.5)/float2(width,height), 0).rgb;
}
uint luma(float3 c) { return (uint)round(16.0 + dot(c,float3(65.481,128.553,24.966))); }
uint chroma(float3 c) {
    uint u = (uint)round(128.0 + dot(c,float3(-37.797,-74.203,112.0)));
    uint v = (uint)round(128.0 + dot(c,float3(112.0,-93.786,-18.214)));
    return u | (v << 8);
}
[numthreads(16,8,1)]
void main(uint3 id : SV_DispatchThreadID) {
    uint x = id.x*4, y = id.y*2;
    if (x >= width || y >= height) return;
    float3 a = pixel(x,y), b = pixel(x+1,y), c = pixel(x+2,y), d = pixel(x+3,y);
    float3 e = pixel(x,y+1), f = pixel(x+1,y+1), g = pixel(x+2,y+1), h = pixel(x+3,y+1);
    nv12.Store(y*stride+x, luma(a)|(luma(b)<<8)|(luma(c)<<16)|(luma(d)<<24));
    nv12.Store((y+1)*stride+x, luma(e)|(luma(f)<<8)|(luma(g)<<16)|(luma(h)<<24));
    nv12.Store((height+id.y)*stride+x, chroma((a+b+e+f)*0.25)|(chroma((c+d+g+h)*0.25)<<16));
}
)";

struct Capture {
    ComPtr<ID3D11Device> device;
    ComPtr<ID3D11DeviceContext> context;
    ComPtr<IDXGIOutputDuplication> desktop;
    ComPtr<ID3D11Texture2D> rgb;
    ComPtr<ID3D11Buffer> yuv, staging;
    UINT width, height, stride;
    bool valid = false;

    bool init(IDXGIAdapter1 *adapter, IDXGIOutput1 *monitor, UINT w, UINT h) {
        if (FAILED(D3D11CreateDevice(adapter, D3D_DRIVER_TYPE_UNKNOWN, nullptr,
                0, nullptr, 0, D3D11_SDK_VERSION,
                &device, nullptr, &context)) || FAILED(monitor->DuplicateOutput(device.Get(), &desktop)))
            return false;
        if (device->GetFeatureLevel() < D3D_FEATURE_LEVEL_11_0) return false;
        DXGI_OUTDUPL_DESC desc{};
        desktop->GetDesc(&desc);
        if (desc.ModeDesc.Width != w || desc.ModeDesc.Height != h ||
            desc.ModeDesc.Format != DXGI_FORMAT_B8G8R8A8_UNORM) return false;
        ComPtr<ID3DBlob> code;
        ComPtr<ID3D11ComputeShader> shader;
        if (FAILED(D3DCompile(convert, sizeof(convert)-1, nullptr, nullptr, nullptr, "main", "cs_5_0",
                D3DCOMPILE_OPTIMIZATION_LEVEL3, 0, &code, nullptr)) ||
            FAILED(device->CreateComputeShader(code->GetBufferPointer(), code->GetBufferSize(), nullptr, &shader)))
            return false;
        D3D11_TEXTURE2D_DESC tex{};
        tex.Width = w; tex.Height = h;
        tex.ArraySize = tex.MipLevels = tex.SampleDesc.Count = 1;
        tex.Format = desc.ModeDesc.Format;
        tex.BindFlags = D3D11_BIND_SHADER_RESOURCE;
        ComPtr<ID3D11ShaderResourceView> source;
        if (FAILED(device->CreateTexture2D(&tex, nullptr, &rgb)) ||
            FAILED(device->CreateShaderResourceView(rgb.Get(), nullptr, &source))) return false;
        D3D11_SAMPLER_DESC sample{};
        sample.Filter = D3D11_FILTER_MIN_MAG_LINEAR_MIP_POINT;
        sample.AddressU = sample.AddressV = sample.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
        sample.ComparisonFunc = D3D11_COMPARISON_NEVER;
        ComPtr<ID3D11SamplerState> sampler;
        if (FAILED(device->CreateSamplerState(&sample, &sampler))) return false;
        UINT size[4] = {width, height, stride};
        D3D11_SUBRESOURCE_DATA values{size, 0, 0};
        D3D11_BUFFER_DESC constant{};
        constant.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
        constant.ByteWidth = sizeof(size);
        ComPtr<ID3D11Buffer> dimensions;
        if (FAILED(device->CreateBuffer(&constant, &values, &dimensions))) return false;
        D3D11_BUFFER_DESC buf{};
        buf.ByteWidth = stride * height * 3 / 2;
        buf.BindFlags = D3D11_BIND_UNORDERED_ACCESS;
        buf.MiscFlags = D3D11_RESOURCE_MISC_BUFFER_ALLOW_RAW_VIEWS;
        D3D11_UNORDERED_ACCESS_VIEW_DESC raw{};
        raw.Format = DXGI_FORMAT_R32_TYPELESS;
        raw.ViewDimension = D3D11_UAV_DIMENSION_BUFFER;
        raw.Buffer.Flags = D3D11_BUFFER_UAV_FLAG_RAW;
        raw.Buffer.NumElements = buf.ByteWidth / 4;
        ComPtr<ID3D11UnorderedAccessView> dest;
        if (FAILED(device->CreateBuffer(&buf, nullptr, &yuv)) ||
            FAILED(device->CreateUnorderedAccessView(yuv.Get(), &raw, &dest))) return false;
        buf.Usage = D3D11_USAGE_STAGING;
        buf.BindFlags = buf.MiscFlags = 0;
        buf.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
        if (FAILED(device->CreateBuffer(&buf, nullptr, &staging))) return false;

        context->CSSetShader(shader.Get(), nullptr, 0);
        context->CSSetShaderResources(0, 1, source.GetAddressOf());
        context->CSSetUnorderedAccessViews(0, 1, dest.GetAddressOf(), nullptr);
        context->CSSetSamplers(0, 1, sampler.GetAddressOf());
        context->CSSetConstantBuffers(0, 1, dimensions.GetAddressOf());
        return true;
    }

    bool update() {
        DXGI_OUTDUPL_FRAME_INFO info{};
        ComPtr<IDXGIResource> resource;
        HRESULT hr = desktop->AcquireNextFrame(valid ? 0 : 50, &info, &resource);
        if (hr == DXGI_ERROR_WAIT_TIMEOUT) return valid;
        if (FAILED(hr)) return false;
        bool changed = !valid || info.LastPresentTime.QuadPart != 0;
        ComPtr<ID3D11Texture2D> frame;
        if (changed && SUCCEEDED(resource.As(&frame))) context->CopyResource(rgb.Get(), frame.Get());
        if (FAILED(desktop->ReleaseFrame())) return false;
        if (!changed) return valid;
        if (!frame) return false;
        context->Dispatch((width + 63) / 64, (height + 15) / 16, 1);
        context->CopyResource(staging.Get(), yuv.Get());
        valid = true;
        return true;
    }
};
}

extern "C" __declspec(dllexport) Capture *open_capture(int x, int y, UINT w, UINT h,
                                                       UINT width, UINT height) {
    if (!width || !height || width > 16384 || height > 16384 || width % 2 || height % 2) return nullptr;
    ComPtr<IDXGIFactory1> factory;
    if (FAILED(CreateDXGIFactory1(IID_PPV_ARGS(&factory)))) return nullptr;
    for (UINT i = 0; ; ++i) {
        ComPtr<IDXGIAdapter1> adapter;
        if (FAILED(factory->EnumAdapters1(i, &adapter))) break;
        for (UINT j = 0; ; ++j) {
            ComPtr<IDXGIOutput> monitor;
            if (FAILED(adapter->EnumOutputs(j, &monitor))) break;
            DXGI_OUTPUT_DESC info{};
            if (FAILED(monitor->GetDesc(&info)) || !info.AttachedToDesktop) continue;
            RECT r = info.DesktopCoordinates;
            if (x != r.left || y != r.top || w != UINT(r.right - r.left) || h != UINT(r.bottom - r.top)
                || info.Rotation != DXGI_MODE_ROTATION_IDENTITY) continue;
            ComPtr<IDXGIOutput1> output;
            if (FAILED(monitor.As(&output))) return nullptr;
            Capture *cap = new (std::nothrow) Capture;
            if (!cap) return nullptr;
            cap->width = width; cap->height = height; cap->stride = (width + 3) & ~3u;
            if (cap->init(adapter.Get(), output.Get(), w, h)) return cap;
            delete cap;
            return nullptr;
        }
    }
    return nullptr;
}

extern "C" __declspec(dllexport) int read_capture(Capture *cap, BYTE *y, UINT pitchY, BYTE *uv, UINT pitchUV) {
    if (!cap || !y || !uv || pitchY < cap->width || pitchUV < cap->width || !cap->update()) return 0;
    D3D11_MAPPED_SUBRESOURCE map{};
    if (FAILED(cap->context->Map(cap->staging.Get(), 0, D3D11_MAP_READ, 0, &map))) return 0;
    const BYTE *source = static_cast<const BYTE *>(map.pData);
    for (UINT i = 0; i < cap->height; ++i, source += cap->stride)
        std::memcpy(y + i * pitchY, source, cap->width);
    for (UINT i = 0; i < cap->height / 2; ++i, source += cap->stride)
        std::memcpy(uv + i * pitchUV, source, cap->width);
    cap->context->Unmap(cap->staging.Get(), 0);
    return 1;
}

extern "C" __declspec(dllexport) void close_capture(Capture *cap) { delete cap; }
