// A small JSON Schema validator for schema/design_ops.schema.json (ADR 0029 D13). It supports
// only the keywords in SUPPORTED_KEYWORDS. A test fails when the schema uses any other keyword,
// so the schema cannot quietly outgrow the validator. Pydantic checks the same fixtures in Python.
import { designOpsSchema } from "./schema.ts";

type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
interface Schema {
  [keyword: string]: unknown;
}

/** Keywords that only describe the schema and are never checked. */
const ANNOTATIONS = ["$schema", "$id", "title", "description", "$defs"];
/** Keywords that constrain a value. */
const CONSTRAINTS = [
  "$ref", "type", "enum", "const", "properties", "required", "additionalProperties", "items",
  "minItems", "maxItems", "maxProperties", "minimum", "maximum", "exclusiveMinimum",
  "exclusiveMaximum", "minLength", "maxLength", "pattern", "oneOf", "propertyNames",
];
export const SUPPORTED_KEYWORDS: readonly string[] = [...ANNOTATIONS, ...CONSTRAINTS];

const isObject = (value: unknown): value is { [key: string]: unknown } =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/** Every keyword in `schema` that the validator does not support, with its path. */
export function unsupportedKeywords(schema: unknown, path = "#"): string[] {
  if (!isObject(schema)) return [];
  const found: string[] = [];
  if ("$ref" in schema && Object.keys(schema).some((key) => !ANNOTATIONS.includes(key) && key !== "$ref")) {
    found.push(`${path}: constraints beside $ref are ignored`);
  }
  for (const [key, value] of Object.entries(schema)) {
    if (!SUPPORTED_KEYWORDS.includes(key)) found.push(`${path}/${key}`);
    else if (key === "type" && !["object", "array", "string", "number", "boolean"].includes(value as string)) found.push(`${path}/type`);
    else if (key === "$ref" && (typeof value !== "string" || !value.startsWith("#/$defs/"))) found.push(`${path}/$ref`);
    else if (key === "items" && !isObject(value)) found.push(`${path}/items`);
    else if (key === "properties" || key === "$defs") {
      for (const [name, child] of Object.entries(value as object)) {
        found.push(...unsupportedKeywords(child, `${path}/${key}/${name}`));
      }
    } else if (key === "additionalProperties" || key === "items") {
      found.push(...unsupportedKeywords(value, `${path}/${key}`));
    } else if (key === "oneOf") {
      (value as unknown[]).forEach((child, i) => {
        found.push(...unsupportedKeywords(child, `${path}/oneOf/${i}`));
      });
    }
  }
  return found;
}

function resolve(root: Schema, ref: string): Schema {
  if (!ref.startsWith("#/$defs/")) throw new Error(`unsupported $ref ${ref}`);
  const found = (root.$defs as Record<string, Schema> | undefined)?.[ref.slice("#/$defs/".length)];
  if (!found) throw new Error(`unknown $ref ${ref}`);
  return found;
}

function typeOk(type: string, value: unknown): boolean {
  switch (type) {
    case "object": return isObject(value);
    case "array": return Array.isArray(value);
    case "string": return typeof value === "string";
    case "number": return typeof value === "number" && Number.isFinite(value);
    case "boolean": return typeof value === "boolean";
    default: throw new Error(`unsupported type ${type}`);
  }
}

const same = (a: unknown, b: unknown): boolean => JSON.stringify(a) === JSON.stringify(b);

function check(root: Schema, schema: Schema, value: unknown, path: string, out: string[]): void {
  if (typeof schema.$ref === "string") return check(root, resolve(root, schema.$ref), value, path, out);
  if (typeof schema.type === "string" && !typeOk(schema.type, value)) {
    out.push(`${path}: must be ${schema.type}`);
    return;
  }
  if ("const" in schema && !same(schema.const, value)) out.push(`${path}: must equal ${JSON.stringify(schema.const)}`);
  if (Array.isArray(schema.enum) && !schema.enum.some((option) => same(option, value))) {
    out.push(`${path}: must be one of ${JSON.stringify(schema.enum)}`);
  }
  if (typeof value === "number") {
    if (typeof schema.minimum === "number" && value < schema.minimum) out.push(`${path}: below ${schema.minimum}`);
    if (typeof schema.maximum === "number" && value > schema.maximum) out.push(`${path}: above ${schema.maximum}`);
    if (typeof schema.exclusiveMinimum === "number" && value <= schema.exclusiveMinimum) out.push(`${path}: not above ${schema.exclusiveMinimum}`);
    if (typeof schema.exclusiveMaximum === "number" && value >= schema.exclusiveMaximum) out.push(`${path}: not below ${schema.exclusiveMaximum}`);
  }
  if (typeof value === "string") {
    const length = [...value].length; // code points, as in Python
    if (typeof schema.minLength === "number" && length < schema.minLength) out.push(`${path}: too short`);
    if (typeof schema.maxLength === "number" && length > schema.maxLength) out.push(`${path}: too long`);
    if (typeof schema.pattern === "string" && !new RegExp(schema.pattern, "u").test(value)) out.push(`${path}: does not match ${schema.pattern}`);
  }
  if (Array.isArray(value)) {
    if (typeof schema.minItems === "number" && value.length < schema.minItems) out.push(`${path}: too few items`);
    if (typeof schema.maxItems === "number" && value.length > schema.maxItems) out.push(`${path}: too many items`);
    if (isObject(schema.items)) value.forEach((item, i) => check(root, schema.items as Schema, item, `${path}/${i}`, out));
  }
  if (isObject(value)) {
    const properties = (schema.properties ?? {}) as Record<string, Schema>;
    if (typeof schema.maxProperties === "number" && Object.keys(value).length > schema.maxProperties) out.push(`${path}: too many properties`);
    for (const name of (schema.required ?? []) as string[]) {
      if (!Object.hasOwn(value, name)) out.push(`${path}: missing ${name}`);
    }
    if (isObject(schema.propertyNames)) {
      for (const name of Object.keys(value)) check(root, schema.propertyNames, name, `${path}/${name}`, out);
    }
    for (const [name, child] of Object.entries(value)) {
      if (Object.hasOwn(properties, name)) check(root, properties[name], child, `${path}/${name}`, out);
      else if (schema.additionalProperties === false) out.push(`${path}: unexpected ${name}`);
      else if (isObject(schema.additionalProperties)) check(root, schema.additionalProperties, child, `${path}/${name}`, out);
    }
  }
  if (Array.isArray(schema.oneOf)) {
    const options = schema.oneOf.map((option) => deref(root, option as Schema));
    // An object whose alternatives are told apart by a `const` property (op, type) is checked
    // against the one alternative it names, so errors are specific and the walk is cheap.
    const named = isObject(value) ? options.filter((option) => discriminates(option, value)) : [];
    if (named.length === 1) return check(root, named[0], value, path, out);
    if (isObject(value) && options.every(hasConst) && named.length === 0) {
      out.push(`${path}: matches no known alternative`);
      return;
    }
    const matches = options.filter((option) => {
      const inner: string[] = [];
      check(root, option, value, path, inner);
      return inner.length === 0;
    });
    if (matches.length !== 1) out.push(`${path}: must match exactly one alternative, matched ${matches.length}`);
  }
}

function deref(root: Schema, schema: Schema): Schema {
  return typeof schema.$ref === "string" ? deref(root, resolve(root, schema.$ref)) : schema;
}

function constProperty(option: Schema): [string, unknown] | null {
  const properties = (option.properties ?? {}) as Record<string, Schema>;
  for (const [name, child] of Object.entries(properties)) if ("const" in child) return [name, child.const];
  return null;
}

const hasConst = (option: Schema): boolean => constProperty(option) !== null;

function discriminates(option: Schema, value: { [key: string]: unknown }): boolean {
  const found = constProperty(option);
  return found !== null && Object.hasOwn(value, found[0]) && same(value[found[0]], found[1]);
}

/** Why `value` does not satisfy `schema`; an empty list means it does. */
export function validate(schema: unknown, value: unknown): string[] {
  const out: string[] = [];
  check(schema as Schema, schema as Schema, value as Json, "#", out);
  return out;
}

/** Why `value` is not a design op; an empty list means it is one. */
export function validateOp(value: unknown): string[] {
  return validate(designOpsSchema, value);
}
