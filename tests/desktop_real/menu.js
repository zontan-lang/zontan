const AUTOMATION_DENIED = -1743;

function permissionMissing(e) {
  return /assistive access/.test(String(e)) || e.errorNumber === AUTOMATION_DENIED;
}

function statusItem(events, processName) {
  for (let tries = 0; tries < 40; tries++) {
    try {
      const items = events.processes.byName(processName).menuBars[0].menuBarItems;
      if (items.length > 0) return items[0];
    } catch (e) {
      if (permissionMissing(e)) throw e;
    }
    delay(0.05);
  }
  throw new Error("no status item for " + processName);
}

function openMenu(item) {
  item.actions.byName("AXPress").perform();
  delay(0.3);
  return item.menus.length > 0 ? item.menus[0] : null;
}

function entryText(entry) {
  let mark = "";
  try { mark = entry.attributes.byName("AXMenuItemMarkChar").value() || ""; } catch (e) {}
  return JSON.stringify(entry.title()) + (entry.enabled() ? "" : " off") + (mark ? " " + mark : "");
}

function entriesText(menu) {
  return menu === null ? "no menu" : menu.menuItems().map(entryText).join(", ");
}

function closeMenu(item) {
  try {
    if (item.menus.length > 0) item.menus[0].actions.byName("AXCancel").perform();
  } catch (e) {}
}

function pickTwice(item) {
  const out = ["title " + JSON.stringify(item.title())];
  let menu = openMenu(item);
  out.push("first " + entriesText(menu));
  menu.menuItems()[2].actions.byName("AXPress").perform();
  delay(0.2);
  menu = openMenu(item);
  delay(2.0);
  out.push("held " + entriesText(menu));
  menu.menuItems()[2].actions.byName("AXPress").perform();
  return out;
}

function readBack(item) {
  const menu = openMenu(item);
  const out = ["title " + JSON.stringify(item.title()) + " entries " + entriesText(menu)];
  closeMenu(item);
  return out;
}

function run(argv) {
  const [mode, processName] = argv;
  const events = Application("System Events");
  let item = null;
  try {
    item = statusItem(events, processName);
    return (mode === "pick" ? pickTwice(item) : readBack(item)).join("\n");
  } catch (e) {
    if (permissionMissing(e)) return "skip " + e;
    if (item !== null) closeMenu(item);
    return "FAIL " + e;
  }
}
