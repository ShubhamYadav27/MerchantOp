#!/usr/bin/env node
import { randomBytes, scryptSync } from "node:crypto";
import { createInterface } from "node:readline/promises";
import { stdin, stdout } from "node:process";

const COST_N = 16384;
const BLOCK_SIZE_R = 8;
const PARALLELISM_P = 1;
const KEY_LENGTH = 64;

function hashPassword(password) {
  if (!password || password.length < 8) {
    throw new Error("Password must be at least 8 characters long.");
  }
  const salt = randomBytes(16);
  const derived = scryptSync(password, salt, KEY_LENGTH, {
    N: COST_N,
    r: BLOCK_SIZE_R,
    p: PARALLELISM_P,
  });
  return `v1$scrypt$${COST_N}$${BLOCK_SIZE_R}$${PARALLELISM_P}$${salt.toString("hex")}$${derived.toString("hex")}`;
}

async function main() {
  let password = process.argv[2];
  if (!password) {
    const rl = createInterface({ input: stdin, output: stdout });
    password = await rl.question("Enter admin password to hash: ");
    rl.close();
  }
  console.log(hashPassword(password));
}

main().catch((err) => {
  console.error(err instanceof Error ? err.message : "Failed to hash password.");
  process.exit(1);
});
