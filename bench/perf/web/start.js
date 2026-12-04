const pages = new URLSearchParams(location.search).get("pages").split(",");
const ROUNDS = Number(new URLSearchParams(location.search).get("rounds") ?? 20);
const pause = (millis) => new Promise((resolve) => setTimeout(resolve, millis));
const median = (values) => [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)];

async function firstFrameOf(page) {
  const frame = document.createElement("iframe");
  frame.style.cssText = "width:400px;height:200px;border:0";
  frame.src = `/measured/${page}.html`;
  document.body.append(frame);
  for (let waited = 0; waited < 3000; waited++) {
    const paint = frame.contentWindow.performance?.getEntriesByName("first-contentful-paint")[0];
    if (paint && frame.contentWindow.shown !== undefined) {
      const times = { shown: frame.contentWindow.shown, paint: paint.startTime };
      frame.remove();
      return times;
    }
    await pause(2);
  }
  throw new Error(`no first paint for ${page}`);
}

async function main() {
  const shown = Object.fromEntries(pages.map((page) => [page, []]));
  const painted = Object.fromEntries(pages.map((page) => [page, []]));
  for (let round = -3; round < ROUNDS; round++) {
    for (const page of pages) {
      const time = await firstFrameOf(page);
      if (round >= 0) {
        shown[page].push(time.shown);
        painted[page].push(time.paint);
      }
      await pause(100);
    }
  }
  return Object.fromEntries(pages.map((page) => [page, { shown: median(shown[page]), shownMin: Math.min(...shown[page]), paint: median(painted[page]), paintMin: Math.min(...painted[page]) }]));
}

addEventListener("load", async () => {
  let code = 0;
  let body;
  try {
    body = JSON.stringify(await main());
  } catch (problem) {
    code = 1;
    body = String(problem?.stack ?? problem);
  }
  await fetch(`/done?exit=${code}`, { method: "POST", body });
});
