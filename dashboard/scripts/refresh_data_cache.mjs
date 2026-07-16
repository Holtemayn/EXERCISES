import {rm} from "node:fs/promises";
import {resolve} from "node:path";

const cacheDirectory = resolve("src/.observablehq/cache/data");

await Promise.all([
  rm(resolve(cacheDirectory, "month.json"), {force: true}),
  rm(resolve(cacheDirectory, "months.json"), {force: true}),
  rm(resolve(cacheDirectory, "weeks.json"), {force: true}),
  rm(resolve(cacheDirectory, "crossfilter.json"), {force: true}),
  rm(resolve(cacheDirectory, "events.json"), {force: true}),
  rm(resolve(cacheDirectory, "weather.json"), {force: true}),
  rm(resolve(cacheDirectory, "staffing.json"), {force: true}),
  rm(resolve(cacheDirectory, "forecast.json"), {force: true}),
  rm(resolve(cacheDirectory, "schedule.json"), {force: true})
]);
