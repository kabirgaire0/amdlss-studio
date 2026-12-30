// Offscreen Vulkan host for the RedOtter DLSSNR-AMD neural renderer.
// No game process, swap chain, hooks or external graphics context are involved.
#include <vulkan/vulkan.h>
#ifndef FRAME_TRANSFER_TEST
#include "nr_runtime.hpp"
#endif
#include <algorithm>
#include <cmath>
#include <map>
#include <array>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#else
#include <unistd.h>
#endif

static void check(VkResult code, const char* op) {
    if (code != VK_SUCCESS)
        throw std::runtime_error(std::string(op) + " failed: VkResult " + std::to_string(code));
}
#define VK_OK(expr) check((expr), #expr)

struct GPU {
    VkInstance instance{};
    VkPhysicalDevice card{};
    VkPhysicalDeviceProperties properties{};
    bool bufferDeviceAddress{};
    VkDevice device{};
    VkQueue queue{};
    uint32_t family{};
    VkCommandPool pool{};
    VkCommandBuffer cmd{};
    VkImage image{};
    VkBuffer staging{};
    VkDeviceMemory pixelMemory{}, imageMemory{};
    void* pixels{};
    VkFormat format = VK_FORMAT_R8G8B8A8_UNORM;
    const VkImageUsageFlags usage = VK_IMAGE_USAGE_TRANSFER_DST_BIT | VK_IMAGE_USAGE_TRANSFER_SRC_BIT |
                                    VK_IMAGE_USAGE_STORAGE_BIT | VK_IMAGE_USAGE_SAMPLED_BIT;
    VkBufferImageCopy region{};

    ~GPU() {
        if (device) {
            vkDeviceWaitIdle(device);
            if (pixels) vkUnmapMemory(device, pixelMemory);
            vkDestroyCommandPool(device, pool, nullptr);
            vkDestroyImage(device, image, nullptr);
            vkDestroyBuffer(device, staging, nullptr);
            vkFreeMemory(device, imageMemory, nullptr);
            vkFreeMemory(device, pixelMemory, nullptr);
            vkDestroyDevice(device, nullptr);
        }
        if (instance) vkDestroyInstance(instance, nullptr);
    }

    VkDeviceMemory allocate(VkMemoryRequirements req, VkMemoryPropertyFlags properties) {
        VkPhysicalDeviceMemoryProperties m;
        vkGetPhysicalDeviceMemoryProperties(card, &m);
        for (uint32_t i=0; i<m.memoryTypeCount; ++i) {
            if ((req.memoryTypeBits & (1u<<i)) && (m.memoryTypes[i].propertyFlags & properties)==properties) {
                VkMemoryAllocateInfo info{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO};
                info.allocationSize = req.size;
                info.memoryTypeIndex = i;
                VkDeviceMemory memory;
                VK_OK(vkAllocateMemory(device, &info, nullptr, &memory));
                return memory;
            }
        }
        throw std::runtime_error("No suitable Vulkan memory type");
    }

    void init(uint32_t width, uint32_t height) {
        VkApplicationInfo app{VK_STRUCTURE_TYPE_APPLICATION_INFO};
        app.pApplicationName = "FrameLift";
        app.apiVersion = VK_API_VERSION_1_3;
        VkInstanceCreateInfo ic{VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO};
        ic.pApplicationInfo = &app;
        VK_OK(vkCreateInstance(&ic, nullptr, &instance));
        uint32_t n = 0;
        VK_OK(vkEnumeratePhysicalDevices(instance, &n, nullptr));
        std::vector<VkPhysicalDevice> cards(n);
        VK_OK(vkEnumeratePhysicalDevices(instance, &n, cards.data()));
        for (auto candidate : cards) {
            VkPhysicalDeviceProperties prop;
            vkGetPhysicalDeviceProperties(candidate, &prop);
            if (prop.vendorID != 0x1002 || prop.deviceType != VK_PHYSICAL_DEVICE_TYPE_DISCRETE_GPU ||
                prop.apiVersion < VK_API_VERSION_1_3) continue;
#ifndef FRAME_TRANSFER_TEST
            if (nr::arch::from_device_id(prop.vendorID, prop.deviceID) != nr::arch::GpuArch::rdna4) continue;
#endif
            card = candidate;
            properties = prop;
            std::cerr << "FrameLift: " << prop.deviceName << '\n';
            break;
        }
        if (!card) throw std::runtime_error("No supported discrete AMD RDNA4 Vulkan 1.3 device");
        vkGetPhysicalDeviceQueueFamilyProperties(card, &n, nullptr);
        std::vector<VkQueueFamilyProperties> families(n);
        vkGetPhysicalDeviceQueueFamilyProperties(card, &n, families.data());
        for (family=0; family<n; ++family) {
            auto f = families[family].queueFlags;
            if ((f & VK_QUEUE_GRAPHICS_BIT) && (f & VK_QUEUE_COMPUTE_BIT)) break;
        }
        if (family==n) throw std::runtime_error("Missing graphics/compute queue");

        const char* extensions[] = {"VK_KHR_cooperative_matrix","VK_EXT_shader_float8",
                                    "VK_KHR_workgroup_memory_explicit_layout"};
        VkPhysicalDeviceShaderFloat8FeaturesEXT fp8{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_SHADER_FLOAT8_FEATURES_EXT};
        VkPhysicalDeviceCooperativeMatrixFeaturesKHR coop{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_COOPERATIVE_MATRIX_FEATURES_KHR, &fp8};
        VkPhysicalDeviceWorkgroupMemoryExplicitLayoutFeaturesKHR layout{
            VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_WORKGROUP_MEMORY_EXPLICIT_LAYOUT_FEATURES_KHR, &coop};
        VkPhysicalDeviceVulkan13Features v13{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_3_FEATURES, &layout};
        VkPhysicalDeviceVulkan12Features v12{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_2_FEATURES, &v13};
        VkPhysicalDeviceVulkan11Features v11{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_1_FEATURES, &v12};
        VkPhysicalDeviceFeatures2 features{VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2, &v11};
        vkGetPhysicalDeviceFeatures2(card, &features);
        bufferDeviceAddress = v12.bufferDeviceAddress;
        if (!coop.cooperativeMatrix || !fp8.shaderFloat8CooperativeMatrix || !fp8.shaderFloat8 ||
            !v12.shaderInt8 || !v12.shaderFloat16 || !v13.subgroupSizeControl || !layout.workgroupMemoryExplicitLayout)
            throw std::runtime_error("The driver does not expose the required RDNA4 FP8 features");
        float priority = 1;
        VkDeviceQueueCreateInfo qi{VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO};
        qi.queueFamilyIndex = family;
        qi.queueCount = 1;
        qi.pQueuePriorities = &priority;
        VkDeviceCreateInfo di{VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO, &features};
        di.pQueueCreateInfos = &qi;
        di.queueCreateInfoCount = 1;
        di.enabledExtensionCount = std::size(extensions);
        di.ppEnabledExtensionNames = extensions;
        VK_OK(vkCreateDevice(card, &di, nullptr, &device));
        vkGetDeviceQueue(device, family, 0, &queue);
        VkCommandPoolCreateInfo pi{VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO};
        pi.queueFamilyIndex = family;
        pi.flags = VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT;
        VK_OK(vkCreateCommandPool(device, &pi, nullptr, &pool));
        VkCommandBufferAllocateInfo ci{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO};
        ci.commandPool = pool;
        ci.commandBufferCount = 1;
        VK_OK(vkAllocateCommandBuffers(device, &ci, &cmd));

        VkMemoryRequirements req{};
        VkBufferCreateInfo bi{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO};
        bi.size = VkDeviceSize(width)*height*4;
        bi.usage = VK_BUFFER_USAGE_TRANSFER_SRC_BIT | VK_BUFFER_USAGE_TRANSFER_DST_BIT;
        VK_OK(vkCreateBuffer(device, &bi, nullptr, &staging));
        vkGetBufferMemoryRequirements(device, staging, &req);
        pixelMemory = allocate(req, VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT);
        VK_OK(vkBindBufferMemory(device, staging, pixelMemory, 0));
        VK_OK(vkMapMemory(device, pixelMemory, 0, bi.size, 0, &pixels));
        VkImageCreateInfo ii{VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO};
        ii.imageType = VK_IMAGE_TYPE_2D;
        ii.format = format;
        ii.extent = {width,height,1};
        ii.mipLevels = ii.arrayLayers = 1;
        ii.samples = VK_SAMPLE_COUNT_1_BIT;
        ii.usage = usage;
        VK_OK(vkCreateImage(device, &ii, nullptr, &image));
        vkGetImageMemoryRequirements(device, image, &req);
        imageMemory = allocate(req, VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT);
        VK_OK(vkBindImageMemory(device, image, imageMemory, 0));
        region.imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT,0,0,1};
        region.imageExtent = ii.extent;
    }

    void transition(VkImageLayout from, VkImageLayout to) {
        VkImageMemoryBarrier barrier{VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER};
        barrier.srcAccessMask = from==VK_IMAGE_LAYOUT_UNDEFINED ? 0 : VK_ACCESS_MEMORY_READ_BIT|VK_ACCESS_MEMORY_WRITE_BIT;
        barrier.dstAccessMask = VK_ACCESS_MEMORY_WRITE_BIT|VK_ACCESS_MEMORY_READ_BIT;
        barrier.oldLayout = from;
        barrier.newLayout = to;
        barrier.srcQueueFamilyIndex = barrier.dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED;
        barrier.image = image;
        barrier.subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT,0,1,0,1};
        vkCmdPipelineBarrier(cmd, VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, VK_PIPELINE_STAGE_ALL_COMMANDS_BIT,
                             0, 0,nullptr,0,nullptr,1,&barrier);
    }

    void begin(bool upload) {
        VK_OK(vkResetCommandBuffer(cmd, 0));
        VkCommandBufferBeginInfo info{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO};
        info.flags = VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT;
        VK_OK(vkBeginCommandBuffer(cmd, &info));
        if (upload) {
            transition(VK_IMAGE_LAYOUT_UNDEFINED,VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL);
            vkCmdCopyBufferToImage(cmd, staging, image, VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL, 1, &region);
            transition(VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,VK_IMAGE_LAYOUT_GENERAL);
        }
    }

    void submit(bool download) {
        if (download) {
            transition(VK_IMAGE_LAYOUT_GENERAL,VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL);
            vkCmdCopyImageToBuffer(cmd, image, VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL, staging, 1, &region);
            VkMemoryBarrier host{VK_STRUCTURE_TYPE_MEMORY_BARRIER};
            host.srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT;
            host.dstAccessMask = VK_ACCESS_HOST_READ_BIT;
            vkCmdPipelineBarrier(cmd,VK_PIPELINE_STAGE_TRANSFER_BIT,VK_PIPELINE_STAGE_HOST_BIT,
                                 0,1,&host,0,nullptr,0,nullptr);
        }
        VK_OK(vkEndCommandBuffer(cmd));
        VkSubmitInfo job{VK_STRUCTURE_TYPE_SUBMIT_INFO};
        job.commandBufferCount = 1;
        job.pCommandBuffers = &cmd;
        VK_OK(vkQueueSubmit(queue, 1, &job, VK_NULL_HANDLE));
        VK_OK(vkQueueWaitIdle(queue));
    }
};

// Compare the finished stack with the same working frame that entered it.
// The luma and chroma gains are independent. Default gains bypass this step.
struct Composite {
    float mix, light, colour, guard;
    bool difference;

    void apply(std::vector<unsigned char>& dst, const std::vector<unsigned char>& src) const {
        for (size_t i=0; i<dst.size(); i+=4) {
            dst[i+3]=src[i+3];
            if (mix==1 && light==1 && colour==1 && guard==0 && !difference) continue;
            const float dr=dst[i]-src[i], dg=dst[i+1]-src[i+1], db=dst[i+2]-src[i+2];
            const float delta=.2126f*dr+.7152f*dg+.0722f*db;
            const float base=.2126f*src[i]+.7152f*src[i+1]+.0722f*src[i+2];
            float dy=delta*light;
            if (guard>0) {
                const float y=std::max(1.f,base);
                dy=std::clamp(dy,y/guard-y,y*guard-y);
            }
            for (int c=0;c<3;++c) {
                const float change=mix*(dy+colour*(dst[i+c]-src[i+c]-delta));
                float result=difference ? 128+4*change : src[i+c]+change;
                dst[i+c]=static_cast<unsigned char>(std::clamp(result+.5f,0.f,255.f));
            }
        }
    }
};

// Sample the unprocessed frame on a sparse grid for optional video cut resets.
static bool sceneCut(const std::vector<unsigned char>& rgba, int w, int h, int threshold,
                     std::vector<int>& prior) {
    unsigned distance=0;
    size_t n=0;
    for (int y=0;y<h;y+=16) for (int x=0;x<w;x+=16) {
        const auto* p=rgba.data()+4*(y*w+x);
        const int luma=(54*p[0]+183*p[1]+19*p[2])/256;
        if (n>=prior.size()) prior.push_back(luma);
        distance+=std::abs(luma-prior[n]);
        prior[n++]=luma;
    }
    return distance*100ull > n*255*threshold;
}

int main(int argc, char** argv) try {
    if (argc<7) throw std::runtime_error("Expected width height intensity tone structure passes");
    const uint32_t w=std::stoul(argv[1]), h=std::stoul(argv[2]);
    const int passes=std::stoi(argv[6]);
    if (w<256 || h<256 || w>3840 || h>3840 || passes<1 || passes>30) throw std::runtime_error("Bad dimensions or passes");
    std::map<std::string,int> options;
    for (int a=7;a<argc;++a) {
        std::string arg=argv[a];
        auto eq=arg.find('=');
        if (eq==std::string::npos) throw std::runtime_error("Expected key=value");
        options[arg.substr(0,eq)]=std::stoi(arg.substr(eq+1));
    }
    auto option=[&](const std::string& key,int fallback) {
        auto it=options.find(key);
        return it==options.end()?fallback:it->second;
    };
    Composite composite{option("mix",100)/100.f,option("light",100)/100.f,option("colour",100)/100.f,
                        option("guard",0)/100.f,option("difference",0)!=0};
    // The upstream core logs via printf as well as C++ streams. Reserve a
    // separate binary descriptor for frames before the runtime starts logging.
#ifdef _WIN32
    if (_setmode(_fileno(stdin), _O_BINARY)==-1 || _setmode(_fileno(stdout), _O_BINARY)==-1)
        throw std::runtime_error("Cannot set binary frame mode");
    const int fd=_dup(_fileno(stdout));
    if (fd<0 || _dup2(_fileno(stderr),_fileno(stdout))<0)
        throw std::runtime_error("Cannot separate logs and frame data");
    auto* stream=_fdopen(fd,"wb");
#else
    const int fd=dup(STDOUT_FILENO);
    if (fd<0 || dup2(STDERR_FILENO,STDOUT_FILENO)<0)
        throw std::runtime_error("Cannot separate logs and frame data");
    auto* stream=fdopen(fd,"wb");
#endif
    if (!stream) throw std::runtime_error("Cannot open frame output");
    const std::unique_ptr<FILE, decltype(&std::fclose)> output(stream,&std::fclose);
    GPU gpu;
    gpu.init(w,h);
#ifndef FRAME_TRANSFER_TEST
    nr::HostDevice host{};
    host.instance=gpu.instance;
    host.physical=gpu.card;
    host.device=gpu.device;
    host.queue=gpu.queue;
    host.queue_family=gpu.family;
    host.arch=nr::arch::from_device_id(gpu.properties.vendorID,gpu.properties.deviceID);
    host.buffer_device_address=gpu.bufferDeviceAddress;
    const bool silver=option("silver",0)!=0;
    std::cerr << "FrameLift: " << nr::arch::name(host.arch)
              << (silver?", CC_SILVER_AARDWOLD":", CC_SMALL_FP8") << ", passes=" << passes << '\n';
    host.queue_lock=[]{};
    host.queue_unlock=[]{};
    nr::RuntimeConfig config{};
    config.root=".";
    config.width=w;
    config.height=h;
    config.colour_format=gpu.format;
    config.network=silver?0:1;
    nr::TemporalConfig temporal{};
    temporal.enable=option("temporal",0)!=0;
    nr::Runtime renderer(host,config,{},temporal);
    renderer.set_style_grade(option("grade",1));
    renderer.set_style_grade_acceleration(option("accelerate",1));
    renderer.set_history_f16(option("halfHistory",1));
    nr::ColourFrame frame{};
    frame.image=gpu.image;
    frame.format=gpu.format;
    frame.width=w;
    frame.height=h;
    frame.before=frame.after=VK_IMAGE_LAYOUT_GENERAL;
    frame.usage=gpu.usage;
    std::vector<nr::Controls> stack(passes);
    for (int i=0;i<passes;++i) {
        auto& controls=stack[i];
        const std::string prefix="p"+std::to_string(i+1)+".";
        controls.style=option(prefix+"style",option("style",0));
        controls.intensity=option(prefix+"intensity",std::stoi(argv[3]))/100.f;
        controls.local_tone=option(prefix+"tone",std::stoi(argv[4]))/100.f;
        controls.local_structure=option(prefix+"structure",std::stoi(argv[5]))/100.f;
        controls.skin_structure=option(prefix+"skin",option("skin",-100))/100.f;
        controls.automatic_mask=option(prefix+"mask",option("mask",1));
        controls.seed_fixed=!option("varyNoise",0);
        controls.noise_every_frame=!controls.seed_fixed;
        controls.pre_history=option("preHistory",1);
        controls.history_strength=option("history",100)/100.f;
    }
    const int cut=option("cut",0);
    std::vector<int> prior;
    bool first=true;
#else
    std::cerr << "Transfer test only. No model loaded.\n";
#endif
    const size_t count=size_t(w)*h;
    std::vector<unsigned char> rgba(count*4), original(count*4);
    while (true) {
        const size_t size=std::fread(original.data(),1,original.size(),stdin);
        if (!size && std::feof(stdin)) break;
        if (size!=rgba.size()) throw std::runtime_error("Truncated input frame");
        std::memcpy(gpu.pixels,original.data(),size);
#ifndef FRAME_TRANSFER_TEST
        const bool reset=(temporal.enable && cut && sceneCut(original,w,h,cut,prior)) || first;
        first=false;
#endif
        for (int pass=0;pass<passes;++pass) {
            gpu.begin(pass==0);
#ifndef FRAME_TRANSFER_TEST
            // Only the first pass compares consecutive source frames. Keep
            // later passes spatial so they never overwrite motion history.
            const auto result=(temporal.enable && pass==0)
                ? renderer.record_temporal(gpu.cmd,frame,stack[pass],{reset,0}).frame
                : renderer.record(gpu.cmd,frame,stack[pass],reset);
            if (!result.applied)
                throw std::runtime_error("DLSSNR-AMD declined this frame");
#endif
            gpu.submit(pass==passes-1);
        }
        std::memcpy(rgba.data(),gpu.pixels,size);
        composite.apply(rgba,original);
        if (std::fwrite(rgba.data(),1,size,output.get())!=size || std::fflush(output.get())) return 1;
    }
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
