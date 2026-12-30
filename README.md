# FrameLift

A local web app for enhancing stills and videos at 1× to 5×. Open a file on disk, compare the preview with the original and render on your own GPU or CPU. The browser controls a local Python service.

![FrameLift showing the original Alpine Drive image on the left and the Cinematic preview on the right, with neural controls and 2× output selected](docs/framelift.png)

*The Cinematic preset applies two neural passes using the optional Windows Radeon renderer.*

## Docker on macOS, Windows and Linux

Use [Docker Desktop](https://docs.docker.com/desktop/) on Mac or Windows with Linux containers, or [Docker Engine with the Compose plugin](https://docs.docker.com/compose/install/linux/) on Linux. Start Docker, open a terminal in this project and run

```sh
docker compose up -d --build --wait
```

Open **[FrameLift on port 8766](http://127.0.0.1:8766)**. This runs a non-root Linux container with Python and FFmpeg included. Compose chooses the host architecture, including Apple Silicon and Intel/AMD machines. The native studio can stay open on port 8765.

| Host | Default Docker renderer | Additional renderer |
| --- | --- | --- |
| Mac, Intel or Apple Silicon | Lanczos + CAS | CPU rendering only in this image |
| Windows | Lanczos + CAS | Optional Windows helper for DLSSNR-AMD and AMD Video SR |
| Linux, x86-64 or ARM64 | Lanczos + CAS | CPU rendering only in this image |

### Files and settings

1. Place media in **`inputs/`** or configure an existing folder below. **Open local** browses this read-only share. Select a file or type a relative path such as `footage/day1.mov` or `/inputs/footage/day1.mov`. The browser receives a preview. Dropping or pasting a file still uploads a temporary copy.
2. Choose an output format, 1×–5× scale and any adjustments. For long videos use **Output → Try 5s** first. Turn on **Save automatically to exports** or click **Save to exports folder** after rendering. These files appear on the host under **`exports/`** and persist when the container is removed.
3. Keep Docker running while jobs finish. Closing the browser is fine. Save results before restarting or replacing the container. Sessions and unsaved history are temporary.

To use large files in place, copy `.env.example` to `.env` and set `FRAMELIFT_INPUTS` to an existing folder on the host. Examples include `D:/Videos`, `/Users/me/Movies` or `/home/me/Videos`. On Windows use forward slashes. Quote paths containing spaces. Set `FRAMELIFT_EXPORTS` to a separate writable directory and change `FRAMELIFT_PORT` if needed. Run the Compose command again after changes. Docker Desktop must have access to the chosen folders.

Linux users can set `FRAMELIFT_UID` and `FRAMELIFT_GID` in `.env` to the numeric results of `id -u` and `id -g` if folder ownership differs from 1000. Use an ordinary user with read access to inputs and write access to exports. Allocate sufficient Docker disk space for uploads, temporary output and the saved file. The Docker build excludes private files, credentials and model binaries.

Use `docker compose logs -f framelift` to see logs, `docker compose ps` to check health and `docker compose down` to stop. The published port is restricted to loopback. Keep it local because the service can read the shared files and has no login.

### Optional Windows Radeon helper

The Windows Vulkan worker and drivers run on the host. [Docker Desktop's Windows GPU passthrough](https://docs.docker.com/desktop/features/gpu/) targets NVIDIA GPU-PV. FrameLift can instead hand individual GPU jobs to a local helper through a dedicated scratch folder. This preserves the neural models, pass editor and motion controls on a compatible Windows Radeon system.

1. Follow the native Windows and DLSSNR-AMD setup below. With an existing verified install, leave the model files in place.
2. From the project folder run these commands in PowerShell. Keep the helper terminal open during GPU jobs.

```powershell
docker compose -f compose.yaml -f compose.radeon.yaml up -d --build --wait
python radeon.py
```

3. Once the helper reports ready, open or reload the Docker studio on port 8766. Select an available Radeon renderer. If you customized the input folder, pass that same directory to the helper, for example `python radeon.py --inputs "D:/Videos"`. The helper uses the host Python, FFmpeg and verified native worker. Its job queue and temporary sessions use `.local/docker-radeon/`. Keep that folder private. The helper opens no network listener.

Stop the helper with Ctrl+C after saving. Use `docker compose -f compose.yaml -f compose.radeon.yaml down` to remove the service. Start the default Compose configuration to return to CPU mode.

## Native Windows quick start

Install Python 3.10+ and a recent FFmpeg build with `ffprobe`, both on PATH. Double-click **Start FrameLift.cmd** or run the following from the project folder.

```sh
python server.py --open
```

The studio runs at [127.0.0.1:8765](http://127.0.0.1:8765). Use `--port 8766` if the port is taken. The server uses the Python standard library. There is no npm build, API key or cloud service.

## Choose a renderer

| Engine | Processing | Availability |
| --- | --- | --- |
| AMD Video SR 1.1 | FFmpeg's AMF hardware super resolution with adjustable sharpness | Enabled after a GPU probe. Tested on Radeon RX 9070 XT with FFmpeg 8.0.1. |
| Lanczos + CAS | CPU Lanczos resampling and contrast-adaptive sharpening | Standard local option |
| DLSS 5 NR · AMD | Vulkan adapter to RedOtter’s DLSSNR-AMD renderer, with Small FP8 and optional Silver Aardwold networks | Requires separate setup and a successful real model test. Tested on RX 9070 XT with DLSSNR-AMD v0.1.2m6. |

The default is the verified neural worker if installed, then AMD Video SR if supported, then Lanczos. A failed render reports an error without changing the selected engine.

**Scale changes both pixel dimensions.** At 5× a 640 × 360 video becomes 3200 × 1800 at the original frame rate. There is no frame generation. Noise reduction and contrast affect the render. Video, WebP and JPEG exports also have a quality slider.

## Use the studio

- In the native app choose **Open local** and browse this computer or paste an absolute path such as `D:\Videos\trip.mp4`. Windows **Copy as path** quotes are accepted. In Docker choose a file under the shared inputs folder. Keep the original in place and unchanged until the render finishes. The browser receives a small comparison image and metadata. Network paths and URLs are unsupported.
- Import PNG, JPEG, WebP, BMP, MP4, MOV, M4V, AVI, MKV or WebM. Export PNG, JPEG, WebP, H.264/AAC MP4 or VP9/Opus WebM. Use PNG for transparency.
- Drag the divider or press 1, 2 or 3 for original, compare or processed. Press F for fullscreen. Use +, − and 0 to zoom or fit. Drag to pan while zoomed. Drop, paste and browser upload still work and create a temporary copy on the server drive.
- **Output** lets you set the clip start and length in seconds. **Try 5s** sets a short test range. Length 0 renders through the end. Preview uses a reduced first frame of the selected range, independent of final compression. **Play** streams the exported video on demand.
- **Save automatically to exports** keeps each finished result in the project's `exports/` folder. You can also click **Save to exports folder** after a render or download the full file. The server uses a hard link where supported to avoid storing the same export twice. Changes made to that saved file in place can affect the session copy.
- Keep the Python server running. Rendering continues with the browser closed. Reopen the studio to check progress or use **History** for the last 12 finished jobs. The server listens only on loopback. Ctrl+C cleans its temporary session on a normal exit. After a crash, old sessions may remain under `.local/`. Session data, local exports and runtime files are excluded from publication.
- **Keep audio** re-encodes the first audio stream when present. Video dimensions round up to even numbers. Work in SDR. HDR metadata, subtitles, additional audio tracks and embedded image metadata are not retained.
- FrameLift has no input file byte or duration cap. RAM, GPU memory, disk space, drivers and codecs still constrain renders. WebP is limited to 16,383 pixels per side, JPEG to 65,535 and this H.264 path to 16,384. Each decoded RGBA output frame must fit below 2 GiB. This per-frame limit is independent of total video size. For very large stills choose PNG. For expensive settings turn off **Auto preview** and refresh manually.

## Experimental DLSSNR-AMD setup

[TheAutomatic's RedOtter](https://github.com/TheAutomatic/dlss-5-amd-project) installs components for games. FrameLift targets its [DLSSNR-AMD component](https://github.com/TheAutomatic/DLSSNR-AMD) directly. The adapter creates its own Vulkan device and streams RGBA through a separate process. It does not install plugins into a game.

This path targets **Windows x64, AMD RDNA4, Vulkan 1.3 with FP8 cooperative matrices**, MSYS2 UCRT64 g++, recent Vulkan headers and loader development files. The reference compiler is `C:\msys64\ucrt64\bin\g++.exe`. In an MSYS2 UCRT64 terminal, the development packages are available via:

```sh
pacman -S --needed mingw-w64-ucrt-x86_64-gcc mingw-w64-ucrt-x86_64-vulkan-headers mingw-w64-ucrt-x86_64-vulkan-loader
```

1. Provide your own supported `nvngx_dlssnr.dll` **310.9.16** or a locally extracted `CC_SMALL_FP8.bin`. The setup tool checks a short list of Steam game locations for the DLL when no path is set.
2. Review [TheAutomatic's v0.1.2m6 release](https://github.com/TheAutomatic/DLSSNR-AMD/releases/tag/v0.1.2m6) and its license and notices. Double-click **Setup DLSSNR.cmd** or pass the model path directly.

```powershell
python scripts/setup_nr.py --model "D:\path\to\nvngx_dlssnr.dll"
```

For an offline install, obtain the [source ZIP](https://github.com/TheAutomatic/DLSSNR-AMD/archive/refs/tags/v0.1.2m6.zip) and [Windows x64 package](https://github.com/TheAutomatic/DLSSNR-AMD/releases/download/v0.1.2m6/DLSSNR-AMD-Vulkan-Windows-0.1.2m6-preview-x86_64.zip) from the maintainer. Supply only trusted, verified archives. The release contains a native model extraction tool which setup runs locally.

```powershell
python scripts/setup_nr.py --source "$HOME\Downloads\DLSSNR-AMD-0.1.2m6.zip" --release "$HOME\Downloads\DLSSNR-AMD-Vulkan-Windows-0.1.2m6-preview-x86_64.zip"
```

3. Setup compiles the adapter, runs a test frame, and checks for changed pixels, expected byte count and preserved alpha. First-time shader compilation can take several minutes. Only a passed test enables the engine. Reload the studio to select **DLSS 5 NR · AMD**. Recheck after driver changes with `python scripts/setup_nr.py --verify-only`.

### Troubleshooting setup

- **Windows error 3221225785 (0xC0000139).** Older builds could pick up incompatible MinGW libraries from another program on PATH. Update the project files and run `python scripts/setup_nr.py` again. The current build links the C++ and threading runtimes into the worker. You can keep your system PATH and installed apps unchanged.
- Setup reuses the downloaded archives and extracted Small FP8 model. Build messages are in `.local/nr-build/compile.log`. GPU diagnostics are in `.local/nr-build/verification.log`.

### Neural rendering controls

If upgrading from the original worker, rebuild with `python scripts/setup_nr.py` to enable these controls. Setup can reuse cached archives and previously extracted models. Small FP8 is required. Silver is available when `CC_SILVER_AARDWOLD.bin` is installed alongside it.

| Section | What to adjust |
| --- | --- |
| Neural | Choose the network, Standard, Natural or Cinematic style and 1–30 neural passes. Type exact values for intensity, local tone and local structure up to 200%. Adjust automatic skin masking, independent skin structure and style grading. |
| Passes | Each invocation processes the previous output. Set intensity retention and whether local tone repeats. Select pass 2 or later and turn on Override to set its own style, intensity, tone, structure and mask. Overridden passes keep their settings when you edit the base. |
| Finish | Blend the neural result with the input. Control luminance transfer, color transfer and highlight protection. Adjust sharpening, noise reduction, contrast, brightness, saturation, gamma and hue. |
| Output | Select model resolution relative to input or output, high-resolution model previews, final resize filter, output format, quality, video range, audio and automatic saving. |

Start with **Relight** for a stronger change in lighting. **Extreme** runs five high-strength passes. High pass counts cost more time and can exaggerate texture, distort faces or introduce speckling. Reduce retention or final mix to soften the result. **My presets** saves settings in browser storage. Double-click a parameter slider to reset it. **Show changes** visualizes the neural difference at 4× gain around gray for preview only.

The game integration can receive data that ordinary videos lack, such as depth and engine motion vectors. **Video & motion** optionally estimates motion on the first pass. Tune history input, strength, precision, scene-cut resets, threshold and noise variation. Later passes run independently on the current result. Fast motion can cause ghosting or flicker. Variable-rate clips use their average frame rate on the raw GPU path.

Model input is aligned to 32 pixels with a 256-pixel minimum side and a 3,840-pixel maximum side. Normal previews cap model input at 1,920 pixels. **Full model resolution in preview** raises that cap to 3,840. The selected resize filter produces the final output dimensions. The comparison frame sent to the browser stays within 1,600 pixels.

### Attribution

Thanks to TheAutomatic for [RedOtter](https://github.com/TheAutomatic/dlss-5-amd-project) and the [DLSSNR-AMD fork](https://github.com/TheAutomatic/DLSSNR-AMD), and to [mochizuki0323](https://gitlab.com/mochizuki0323/DLSSNR-AMD) for the original DLSSNR-AMD runtime. TheAutomatic's components have noncommercial terms. See the [RedOtter notice](https://github.com/TheAutomatic/dlss-5-amd-project/blob/v2.0/NOTICE), [DLSSNR-AMD license](https://github.com/TheAutomatic/DLSSNR-AMD/blob/v0.1.2m6/LICENSE) and [notice](https://github.com/TheAutomatic/DLSSNR-AMD/blob/v0.1.2m6/NOTICE). Keep those notices with upstream files. No game files, model weights, upstream code, FFmpeg binaries or driver files are bundled in this repository. This independent project is unaffiliated with NVIDIA and AMD.

## Testing

Run `docker build --target test .` for the CPU tests inside the image. The Docker workflow runs the test build and a live Compose smoke test on x86-64 and ARM64 Linux runners. It mounts the sample folder as inputs, renders a JPEG through the HTTP API and checks that the saved result remains after teardown. To repeat that test locally, set `FRAMELIFT_INPUTS=./public` before starting Compose and run `python test/docker_smoke.py` from the host with the same port and exports settings in the shell. The test saves a sample JPEG.

For the native test suite, run

```sh
python -m unittest discover -s test -v
python test/vulkan_smoke.py
```

The first command exercises the HTTP API and FFmpeg, including direct file access with a sparse MP4 over 2 GiB, background exports, clip selection, pass settings, transparency, audio, range downloads, errors and cancellation. It skips optional engines when unavailable. The second builds a transfer-only executable for a supported AMD PC and checks round-trip frame integrity. It does not run inference or enable the engine.

For an optional interface integration test, start the studio, install Node 22+ and jsdom (`npm install --no-save jsdom`), then run `node test/interface.cjs`. It uses the sample to verify controls, upload, export, download and history. It does not test browser layout or video decoding.

## Source packages

`python scripts/publish.py` creates a ZIP and Git bundle under `dist/` from a fixed list of project files. With Git and GitHub CLI signed in, **Publish to GitHub.cmd** creates the public `amdlss-studio` repository on the active personal account and pushes the same files. It also accepts an empty public repository or a new one initialized with only a README. It never force-pushes.

<details><summary>Sample image provenance</summary>

The built-in OpenAI image generator created [public/alpine.png](public/alpine.png) as an example input. Prompt used:

> High-end automotive editorial photograph. A vivid vermilion orange, modified vintage 1970s German 911-style widebody sports coupe on a winding alpine pass, seen low from behind in three-quarter view with its nose pointing to the right. Entire car centered in lower middle, fills 65% of frame width. Glossy orange curved fenders, ducktail spoiler, immaculate black wheels with polished rims. Towering rugged, sunlit Dolomite spires, evergreen trees and dark teal valleys, warm golden-hour sunlight grazing the mountain peaks. Cinematic natural color, crisp tiny details, interesting shadows, dramatic contrast, 35mm, landscape 16:10. One single borderless photo, no text, no marks, no logos, no split view, no UI.

</details>
