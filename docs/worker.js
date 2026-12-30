// Runs the cat's own Python (art/source.js) away from the page, so that it can't make scrolling stutter.
// The page loads this file too: opened straight from disk it can't start a worker from a file, only from text.
function deskcat() {
  let turn;
  onmessage = async ({ data }) => {
    try {
      if (data.turn) return postMessage({ drawn: turn(data.turn) });
      importScripts(data.base + 'pyodide.js');
      const python = await loadPyodide({ indexURL: data.base });
      python.FS.mkdirTree('/cat/deskcat');
      for (const name in data.source) python.FS.writeFile('/cat/' + name, data.source[name]);
      turn = python.runPython('import sys; sys.path.insert(0, "/cat"); from stage import turn; turn');
      postMessage({ ready: true });
    } catch (e) { postMessage({ error: String(e) }); }
  };
}
if (self.importScripts) deskcat();
