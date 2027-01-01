import { Config } from '@remotion/cli/config';

Config.setVideoImageFormat('jpeg');
Config.setJpegQuality(95);
Config.setChromiumOpenGlRenderer('swangle');
Config.setCodec('h264');
Config.setPixelFormat('yuv420p');
// BT.709 tags + conversion make ffmpeg emit limited-range yuv420p (not full-range yuvj420p),
// which is the H.264 profile/colour tagging TikTok expects.
Config.setColorSpace('bt709');
Config.setConcurrency(4);
Config.setOverwriteOutput(true);
