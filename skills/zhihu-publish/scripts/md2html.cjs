#!/usr/bin/env node
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { marked } = require(path.join(__dirname, "vendor", "marked.umd.js"));

const input = process.argv[2];
const text =
  input && input !== "-"
    ? fs.readFileSync(input, "utf8")
    : fs.readFileSync(0, "utf8");

process.stdout.write(marked.parse(text, { gfm: true, breaks: false }));
