import { writeFile } from "node:fs/promises";
import openapiTS, { astToString } from "openapi-typescript";

const source = process.env.OPENAPI_URL ?? "http://localhost:8000/openapi.json";
const output = new URL("../src/types/openapi.d.ts", import.meta.url);

const schema = await openapiTS(new URL(source));
await writeFile(output, `${astToString(schema)}\n`, "utf8");
console.log(`Generated ${output.pathname} from ${source}`);
