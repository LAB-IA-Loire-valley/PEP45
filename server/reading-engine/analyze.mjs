import { readFileSync } from "node:fs";
import { phonemes, syllables } from "@dyscolor/syllabify-fr-wasm";

const words = JSON.parse(readFileSync(0, "utf8"));
const result = Object.create(null);

for (const word of words) {
  result[word] = { syllables: syllables(word), phonemes: phonemes(word) };
}

process.stdout.write(JSON.stringify(result));
