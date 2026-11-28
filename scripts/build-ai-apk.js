#!/usr/bin/env node
/**
 * Adonai AI Team — Android APK Builder
 *
 * Builds the standalone agent-console APK (com.adonaithrift.aiteam,
 * dist/adonai-ai-team.apk) with the shared Gradle builder in
 * scripts/build-pos-apk.js. This app opens straight into the AI Team
 * console and contains no POS register, Admin Suite or rider pages.
 *
 * Usage:
 *   node scripts/build-ai-apk.js            # release build (signed)
 *   node scripts/build-ai-apk.js --debug    # debug build (debug-signed)
 */
const { buildApk } = require('./build-pos-apk');

if (require.main === module) {
  buildApk({ target: 'ai', debug: process.argv.includes('--debug') });
}

module.exports = { buildApk };
