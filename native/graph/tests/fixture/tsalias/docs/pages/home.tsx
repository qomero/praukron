import { buildToc } from "~/toc";

export function Home(): string[] {
  return buildToc("home");
}
