ObjC.import("AppKit");
ObjC.import("CoreGraphics");
ObjC.bindFunction("CGPreflightScreenCaptureAccess", ["bool", []]);

const ON_SCREEN_ONLY = 1;
const NO_WINDOW = 0;
const NORMAL_LAYER = 0;
const TRIES = 30;
const TRY_SECONDS = 0.1;

function windowOf(pid) {
  const windows = ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(ON_SCREEN_ONLY, NO_WINDOW)));
  return windows.find(w => w.kCGWindowOwnerPID === pid && w.kCGWindowLayer === NORMAL_LAYER);
}

function centerColor(path) {
  const image = $.NSBitmapImageRep.imageRepWithContentsOfFile(path);
  const color = image.colorAtXY(image.pixelsWide / 2, image.pixelsHigh / 2).colorUsingColorSpace($.NSColorSpace.sRGBColorSpace);
  return [color.redComponent, color.greenComponent, color.blueComponent].map(c => Math.round(c * 255));
}

function pageGreen([red, green, blue]) {
  return green > 100 && green > red + 60 && green > blue + 60;
}

function run(argv) {
  const [pid, path] = argv;
  if (!$.CGPreflightScreenCaptureAccess()) return "skip no Screen Recording permission for this terminal";
  const shell = Application.currentApplication();
  shell.includeStandardAdditions = true;
  let seen = "no window";
  for (let tried = 0; tried < TRIES; tried++) {
    const window = windowOf(Number(pid));
    if (window) {
      shell.doShellScript("/usr/sbin/screencapture -x -o -l " + window.kCGWindowNumber + " " + quoted(path));
      const color = centerColor(path);
      if (pageGreen(color)) return "drawn";
      seen = "center " + color.join(" ");
    }
    delay(TRY_SECONDS);
  }
  return "not drawn, " + seen;
}

function quoted(text) {
  return "'" + text.replace(/'/g, "'\\''") + "'";
}
