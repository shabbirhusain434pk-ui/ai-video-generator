
const puppeteer = require("puppeteer");
const fs = require("fs");
const path = require("path");
const { spawnSync } = require("child_process");


function numberEnv(name, fallback) {
  const value = Number(process.env[name]);

  return Number.isFinite(value) && value > 0
    ? value
    : fallback;
}


function readHtmlConfig(html) {

  const read = (key, fallback) => {

    const pattern = new RegExp(
      String.raw`(?:window\.)?${key}\s*=\s*(\d+(?:\.\d+)?)`,
      "i"
    );

    const match = html.match(pattern);

    return match ? Number(match[1]) : fallback;
  };

  return {
    duration: numberEnv(
      "VIDEO_DURATION",
      read("VIDEO_DURATION", 30)
    ),

    fps: numberEnv(
      "VIDEO_FPS",
      read("VIDEO_FPS", 30)
    ),

    width: numberEnv(
      "VIDEO_WIDTH",
      read("VIDEO_WIDTH", 1280)
    ),

    height: numberEnv(
      "VIDEO_HEIGHT",
      read("VIDEO_HEIGHT", 720)
    ),
  };
}


function assertSafeConfig(config) {

  if (config.duration < 1 || config.duration > 300) {
    throw new Error(
      `Invalid duration: ${config.duration}. Allowed: 1–300 seconds.`
    );
  }

  if (config.fps < 1 || config.fps > 60) {
    throw new Error(
      `Invalid FPS: ${config.fps}. Allowed: 1–60.`
    );
  }

  if (
    config.width < 320 ||
    config.width > 1920 ||
    config.height < 320 ||
    config.height > 1920
  ) {
    throw new Error(
      `Invalid video dimensions: ${config.width}x${config.height}.`
    );
  }
}


(async () => {

  let browser;

  const htmlPath = process.env.HTML_PATH || "animation.html";
  const outputPath = process.env.OUTPUT_PATH || "output.mp4";
  const framesDir = process.env.FRAMES_DIR || "frames";

  try {

    if (!fs.existsSync(htmlPath)) {
      throw new Error(
        `HTML input file not found: ${htmlPath}`
      );
    }

    const html = fs.readFileSync(htmlPath, "utf8");

    const config = readHtmlConfig(html);

    assertSafeConfig(config);

    const fps = Math.round(config.fps);
    const duration = config.duration;
    const width = Math.round(config.width);
    const height = Math.round(config.height);

    const totalFrames = Math.ceil(duration * fps);

    console.log(
      `Rendering ${duration}s at ${fps}fps, ` +
      `${width}x${height} (${totalFrames} frames)`
    );


    // Prepare frame directory

    fs.rmSync(framesDir, {
      recursive: true,
      force: true
    });

    fs.mkdirSync(framesDir, {
      recursive: true
    });

    fs.rmSync(outputPath, {
      force: true
    });


    // Launch Chromium

    browser = await puppeteer.launch({

      headless: true,

      args: [
        "--no-sandbox",
        "--disable-setuid-sandbox",
        "--disable-dev-shm-usage",
        "--disable-gpu",
      ],

    });


    const page = await browser.newPage();

    await page.setViewport({

      width,
      height,
      deviceScaleFactor: 1,

    });

    page.setDefaultTimeout(30000);


    // Capture browser errors

    page.on("console", (message) => {

      if (message.type() === "error") {
        console.error(
          "Browser console:",
          message.text()
        );
      }

    });


    page.on("pageerror", (error) => {

      console.error(
        "Browser page error:",
        error.message
      );

    });


    // Load animation HTML

    await page.setContent(
      html,
      {
        waitUntil: "domcontentloaded",
        timeout: 60000
      }
    );


    // Wait for fonts, images and browser layout

    await page.evaluate(async () => {

      if (document.fonts && document.fonts.ready) {
        await document.fonts.ready;
      }

      const images = Array.from(
        document.images || []
      );

      await Promise.all(
        images.map((img) => {

          if (img.complete) {
            return Promise.resolve();
          }

          return new Promise((resolve) => {

            img.addEventListener(
              "load",
              resolve,
              { once: true }
            );

            img.addEventListener(
              "error",
              resolve,
              { once: true }
            );

          });

        })
      );

      await new Promise((resolve) =>
        requestAnimationFrame(() =>
          requestAnimationFrame(resolve)
        )
      );

    });


    // Check animation controller

    const hasFunction = await page.evaluate(
      () => typeof window.setAnimationTime === "function"
    );

    if (!hasFunction) {

      throw new Error(
        "window.setAnimationTime(percent) is not defined in the generated HTML."
      );

    }


    // Test first frame

    await page.evaluate(() => {
      window.setAnimationTime(0);
    });

    await page.evaluate(() =>
      new Promise((resolve) =>
        requestAnimationFrame(() =>
          requestAnimationFrame(resolve)
        )
      )
    );


    // Frame-by-frame rendering

    for (let i = 0; i < totalFrames; i++) {

      const percent = totalFrames <= 1
        ? 100
        : (i / (totalFrames - 1)) * 100;


      await page.evaluate((p) => {

        window.setAnimationTime(p);

      }, percent);


      // Wait for browser paint

      await page.evaluate(() =>
        new Promise((resolve) =>
          requestAnimationFrame(() =>
            requestAnimationFrame(resolve)
          )
        )
      );


      const filename = path.join(
        framesDir,
        `frame_${String(i).padStart(6, "0")}.png`
      );


      await page.screenshot({

        path: filename,
        type: "png",
        omitBackground: false,

      });


      if (i % 100 === 0 || i === totalFrames - 1) {

        console.log(
          `Rendered frame ${i + 1}/${totalFrames}`
        );

      }

    }


    // Close browser

    await browser.close();

    browser = null;


    // FFmpeg encoding

    const ffmpegArgs = [

      "-y",

      "-framerate",
      String(fps),

      "-i",
      path.join(framesDir, "frame_%06d.png"),

      "-frames:v",
      String(totalFrames),

      "-c:v",
      "libx264",

      "-preset",
      "veryfast",

      "-crf",
      "20",

      "-pix_fmt",
      "yuv420p",

      "-movflags",
      "+faststart",

      outputPath,

    ];


    console.log(
      "Encoding MP4 with FFmpeg..."
    );


    const ffmpeg = spawnSync(
      "ffmpeg",
      ffmpegArgs,
      {
        encoding: "utf8",
        maxBuffer: 20 * 1024 * 1024,
      }
    );


    if (ffmpeg.error) {
      throw ffmpeg.error;
    }


    if (ffmpeg.status !== 0) {

      console.error(
        ffmpeg.stdout || ""
      );

      console.error(
        ffmpeg.stderr || ""
      );

      throw new Error(
        `FFmpeg exited with code ${ffmpeg.status}`
      );

    }


    // Verify output

    if (
      !fs.existsSync(outputPath) ||
      fs.statSync(outputPath).size < 10000
    ) {

      throw new Error(
        "FFmpeg did not create a valid MP4 output."
      );

    }


    console.log(
      `SUCCESS: ${outputPath} ` +
      `(${fs.statSync(outputPath).size} bytes)`
    );


  } catch (error) {

    console.error(
      "RENDER FAILED:",
      error.stack || error.message || error
    );

    process.exitCode = 1;


  } finally {

    if (browser) {

      await browser.close().catch(() => {});

    }

  }

})();
