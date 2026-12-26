import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const appJs = readFileSync(
    resolve(here, "../../operator_panel/static/operator_panel/js/app.js"),
    "utf8",
);

test("normal TEXT and TEXTAREA fields receive the selected color immediately", () => {
    assert.match(appJs, /function syncNormalFieldTextColor\(control\)/);
    assert.match(appJs, /field\.querySelector\('input\[type="text"\], textarea'\)/);
    assert.match(appJs, /textField\.style\.color = enabled\.checked \? colorPicker\.value : "";/);
    assert.match(appJs, /document\.addEventListener\("input", \(event\) =>/);
    assert.match(appJs, /document\.addEventListener\("change", \(event\) =>/);
    assert.match(appJs, /document\.querySelectorAll\("\.df-field-text-color"\)/);
});
