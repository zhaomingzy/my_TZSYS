import fs from 'fs';
import os from 'os';
import path from 'path';
import { pathToFileURL } from 'url';

function findPdfjsModule() {
  const candidates = [];
  if (process.env.NODE_PATH) {
    candidates.push(...process.env.NODE_PATH.split(path.delimiter));
  }
  candidates.push(
    path.join(process.cwd(), 'node_modules'),
    path.join(
      os.homedir(),
      '.cache',
      'codex-runtimes',
      'codex-primary-runtime',
      'dependencies',
      'node',
      'node_modules',
    ),
  );

  for (const candidate of candidates) {
    const modulePath = path.join(candidate, 'pdfjs-dist', 'legacy', 'build', 'pdf.mjs');
    if (fs.existsSync(modulePath)) {
      return modulePath;
    }
  }
  throw new Error('Cannot find pdfjs-dist/legacy/build/pdf.mjs');
}

const filePath = process.argv[2];

if (!filePath) {
  console.error('missing PDF path');
  process.exit(2);
}

try {
  globalThis.DOMMatrix ||= class DOMMatrix {};
  globalThis.ImageData ||= class ImageData {};
  globalThis.Path2D ||= class Path2D {};
  const { getDocument } = await import(pathToFileURL(findPdfjsModule()).href);
  const data = new Uint8Array(fs.readFileSync(filePath));
  const loadingTask = getDocument({
    data,
    disableWorker: true,
    useSystemFonts: true,
  });
  const pdf = await loadingTask.promise;
  const pages = [];

  for (let pageNumber = 1; pageNumber <= pdf.numPages; pageNumber += 1) {
    const page = await pdf.getPage(pageNumber);
    const content = await page.getTextContent();
    const text = content.items
      .map((item) => ('str' in item ? item.str : ''))
      .filter(Boolean)
      .join(' ');
    if (text.trim()) {
      pages.push(text.trim());
    }
  }

  // Form feed preserves page boundaries for the Python layout analyzer.
  console.log(pages.join('\f\n'));
} catch (error) {
  console.error(error?.message || String(error));
  process.exit(1);
}
