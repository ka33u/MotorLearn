# 音视频课件实测记录

2026-12-12 在 macOS arm64、Python 3.12、imageio-ffmpeg 的 FFmpeg 7.1 环境复测。旧版来自 `471e760`。仅使用隔离的本地转换目录与临时数据库。未导入正式课程，仓库不包含第三方原件、转码视频或封面。

## 原件与复现依据

从 NASA Science 各课程页面的下载项取样。素材用于验证格式兼容性，重新发布前请核对各页面署名及 [NASA 素材使用说明](https://www.nasa.gov/nasa-brand-center/images-and-media/)。

| 本地标识 | 来源及格式 | 字节 | SHA-256 |
| --- | --- | ---: | --- |
| av-solar.mp4 | [太阳系课程](https://science.nasa.gov/eclips/videos/what-is-a-solar-system/) · AV1 10 位 / AAC | 22613978 | `3f4e16d88fe18f10b48363c7ea90269550def2a5fa90b36ddd61f4314821baec` |
| hubble.mp4 | [哈勃望远镜供电课程](https://science.nasa.gov/eclips/videos/how-the-hubble-telescope-is-powered-in-space/) · H.264 / AAC | 70746221 | `0cce577c65bee8cf628e2278e313baa404b1015d6ed7cbaa8154fb335d1c5943` |
| av-planet.webm | [行星课程](https://science.nasa.gov/resource/what-is-a-planet/) · VP8 / Vorbis | 21653219 | `54c12ad4b5ff8672f5ef885e739abfb27860daee6b64b5d687fd93b85954e214` |
| planet.mov | [行星课程](https://science.nasa.gov/resource/what-is-a-planet/) · H.264 / AAC | 23940434 | `50560aa64869a9d4feaa33bc3d16f97201e8743d5e42abc11bd500b0e24f43f1` |
| av-rover.mp3 | [毅力号火星车实录](https://science.nasa.gov/resource/sounds-of-perseverance-mars-rover-driving-sol-16-90-second-highlights/) · MP3 | 2725522 | `fb95abc9f886f73432af301ea2af2352a35cc5b0122f55d96a5452247c9fb258` |
| av-rover.wav | [毅力号火星车实录](https://science.nasa.gov/resource/sounds-of-perseverance-mars-rover-driving-sol-16-90-second-highlights/) · PCM 16 位 | 14994044 | `7a6642b722a031dbf5e273740dca081dea0ff2727d911c291472f28bb522400c` |

另核实两份不完整文件与对应原件开头逐字节相同，可按以下长度截取复现。

| 截断来源 | 字节 | SHA-256 | 旧版报告成功时的实际长度 / 声明长度 |
| --- | ---: | --- | --- |
| planet.mov | 11309431 | `89061d7163d53ab9cd9fdb2152407052951f45d744f8f9640fdeb39ae111a575` | 226.993 / 473.45 秒 |
| hubble.mp4 | 22903363 | `d5df6f519f99191721ab44254e2c7295120bb8ea1351cea7392854c522619681` | 108.208 / 428.64 秒 |

## 结果

各轮均按源文件 SHA-256 命名移去扩展名，调用 `audiovisual`，以单调时钟记录本地转换耗时，不含网络传输、队列、额外的成品全程解码。清晰度设置为 360、720、1080，同高档位合并，最大高度受原片限制。每个数据为单次测量，机器负载会影响结果。

| 样本 | 旧版用时（秒） | 第二轮（秒） | 第三轮（秒） | 第三轮的成品时长（秒） | 清晰度与每档分片数 |
| --- | ---: | ---: | ---: | ---: | --- |
| 太阳系 MP4 | 46.296 | 26.142 | 26.181 | 358.158 | 360p、480p 各 72 |
| 哈勃 MP4 | 23.738 | 15.102 | 15.162 | 428.595 | 360p、480p 各 86 |
| 行星 WebM | 6.013 | 5.885 | 5.858 | 473.440 | 360p 共 95 |
| 行星 MOV | 6.269 | 6.323 | 6.239 | 473.440 | 360p 共 95 |
| 火星车 MP3 | 0.803 | 0.814 | 0.770 | 85.05 | AAC / M4A |
| 火星车 WAV | 0.837 | 0.886 | 0.843 | 85.00 | AAC / M4A |

1. 第一轮中四份视频的首帧封面均为黑色或近黑色。两份残片都能被完整解码到清单结尾，旧版把它们判为成功，学员看到的结尾却远早于原件标注时长。
2. 第二轮改为多档共享一次主解码，按转换时间上报进度，跳过近乎纯色封面并在解码出错时停止。四份视频均取到第 10 秒的有效画面，两个残片都被拒绝。行星片头有大面积黑色背景，保留可辨识的行星图与标题。
3. 第三轮增加短片时长、分片顺序、非空文件、清单结尾及音频成品检查，两个残片仍被拒绝。对 6 份 HLS 清单强制映射音视频各一轨，全程解码 506 个分片，确认 H.264、yuv420p 和 AAC 双声道。两份 M4A 也全程解码通过。太阳系转换进度回调从 2 次增加到 47 次，哈勃从 2 次增加到 30 次。
4. 补测可变码率裸 AAC 时，改变静音所在区间让两条 30 秒合成录音分别被估为 4.46 秒、499.03 秒。改用成品 M4A 时长后，两条录音都返回 30.02 秒。来源有明确时长时才据其判断成品是否过短。第四轮复验 MP3 和 WAV 均通过，用时 0.841、0.848 秒，返回的时长分别为 85.05、85.00 秒。

## 可重复验证和边界

- 在项目根目录执行 `.venv/bin/python -m pytest -q tests/test_media.py`。八项离线测试覆盖黑屏开场、无扩展名、双档带音轨、旋转无声视频、截断、类型不符、专辑封面、短音频、可变码率 AAC、档位及清单异常。另用两秒合成样本逐一试转 MP4、MOV、WebM、M4V、AVI、WMV、FLV、MKV、MP3、WAV、AAC、M4A。
- 复测真实输出时，逐档执行 `ffmpeg -v error -xerror -i 360.m3u8 -map 0:v:0 -map 0:a:0 -f null -`，音频执行 `ffmpeg -v error -xerror -i audio.m4a -map 0:a:0 -f null -`。对比各档 `#EXTINF` 时长和、成品 M4A 实际时长与原件。生产转换仅检查编码过程和清单等完整性，额外全程解码用于本次验收。
- 时长检查允许短于声明值的误差，取原时长的 10% 与「1.5 秒和原时长 1% 的较大者」中较小值。无准确时长、末尾很短的缺失或文件本身已被重新封装的情况仍可能漏检。封面有限次采样，纯黑视频仍可能得到黑色封面。
- 当前仅使用第一路非封面视频及第一路音频。未验证多语言音轨切换、HDR 色彩保真、长达数小时的录制、高并发、实体移动设备或弱网表现。上述计时与结果仅对应本机转换层。
