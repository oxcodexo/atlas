import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const localesDir = path.join(here, "..", "src", "locales");
const languages = ["en", "fr"];

function flatten(value, prefix = "", result = new Map()) {
  if (value === null || typeof value !== "object" || Array.isArray(value)) {
    result.set(prefix, value);
    return result;
  }
  for (const [key, child] of Object.entries(value)) {
    const next = prefix ? `${prefix}.${key}` : key;
    flatten(child, next, result);
  }
  return result;
}

function load(language) {
  const file = path.join(localesDir, `${language}.json`);
  return flatten(JSON.parse(readFileSync(file, "utf8")));
}

const catalogs = Object.fromEntries(
  languages.map((language) => [language, load(language)]),
);
const [reference, ...others] = languages;
const referenceKeys = new Set(catalogs[reference].keys());
let failed = false;

for (const language of others) {
  const keys = new Set(catalogs[language].keys());
  for (const key of referenceKeys) {
    if (!keys.has(key)) {
      console.error(`[locales] ${language}: missing key ${key}`);
      failed = true;
    }
  }
  for (const key of keys) {
    if (!referenceKeys.has(key)) {
      console.error(`[locales] ${language}: extra key ${key}`);
      failed = true;
    }
  }
}

for (const language of languages) {
  for (const [key, value] of catalogs[language]) {
    if (typeof value !== "string" || value.trim() === "") {
      console.error(`[locales] ${language}: empty or non-string value for ${key}`);
      failed = true;
    }
  }
}

if (failed) {
  process.exit(1);
}

console.log(`[locales] ${languages.join(" and ")} catalogs match (${referenceKeys.size} keys).`);
