#!/usr/bin/env node
/**
 * Adonai AI Team — Mobile Asset Bundler
 *
 * Copies ONLY the agent console application (ai-team.html + js/ai-team.js)
 * to ai-team-dist and the Android assets folder. The AI Team APK must never
 * contain the POS register, Admin Suite or rider app: managers install a
 * separate app that opens straight into the agent console. The target folder
 * is cleaned first so a previous bundle can never leak other pages in.
 */
const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const AI_DIST = path.join(ROOT, 'ai-team-dist');
const ANDROID_ASSETS = path.join(ROOT, 'android', 'app', 'src', 'main', 'assets', 'public');

/** Every file the AI Team app loads, as repo-relative paths. */
const AI_FILES = [
  'ai-team.html',
  'manifest-ai.json',
  'css/ai-team.css',
  'js/ai-team.js',
  'assets/ai-icon-192.png',
  'assets/ai-icon-512.png',
  'assets/ai-icon-maskable-512.png',
  'assets/ai-icon-apple-touch.png',
  'assets/adonai-logo-horizontal-light.svg'
];

function bundleTo(targetDir) {
  fs.rmSync(targetDir, { recursive: true, force: true });
  fs.mkdirSync(targetDir, { recursive: true });

  for (const f of AI_FILES) {
    const src = path.join(ROOT, f);
    if (!fs.existsSync(src)) {
      throw new Error(`[AI Team Bundler] Required application file is missing: ${f}`);
    }
    const dest = path.join(targetDir, f);
    fs.mkdirSync(path.dirname(dest), { recursive: true });
    fs.copyFileSync(src, dest);
  }

  // Default entry inside the Android WebView: the agent console, nothing else.
  const indexRedirect = `<!DOCTYPE html><html><head><meta http-equiv="refresh" content="0; url=ai-team.html"></head><body><script>location.replace('ai-team.html');</script></body></html>`;
  fs.writeFileSync(path.join(targetDir, 'index.html'), indexRedirect, 'utf8');
}

function bundleAiTeam() {
  console.log('[AI Team Bundler] Bundling Adonai AI Team web application assets...');
  bundleTo(AI_DIST);
  console.log('  -> Generated webDir bundle in:', path.relative(ROOT, AI_DIST));
  bundleTo(ANDROID_ASSETS);
  console.log('  -> Synchronized native Android assets in:', path.relative(ROOT, ANDROID_ASSETS));
  console.log('[AI Team Bundler] Build complete.');
}

if (require.main === module) {
  bundleAiTeam();
}

module.exports = { bundleAiTeam, AI_DIST, ANDROID_ASSETS, AI_FILES };
