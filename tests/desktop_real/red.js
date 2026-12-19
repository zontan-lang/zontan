const AUTOMATION_DENIED = -1743;

function permissionMissing(e) {
  return /assistive access/.test(String(e)) || e.errorNumber === AUTOMATION_DENIED;
}

function run(argv) {
  const [verb, pid, text] = argv;
  const events = Application("System Events");
  const target = () => events.processes.whose({ unixId: Number(pid) })[0];
  const frontmost = () => { try { return target().attributes.byName("AXFrontmost").value() === true; } catch (e) { return false; } };
  try {
    if (verb === "red") {
      const button = target().windows[0].buttons().filter(b => { try { return b.subrole() === "AXCloseButton"; } catch (e) { return false; } })[0];
      button.actions.byName("AXPress").perform();
      return "pressed";
    }
    if (!frontmost()) { target().frontmost = true; delay(0.5); }
    if (!frontmost()) return "FAIL not the active application";
    events.keystroke(text);
    return "typed";
  } catch (e) {
    return permissionMissing(e) ? "skip " + e : "FAIL " + e;
  }
}
