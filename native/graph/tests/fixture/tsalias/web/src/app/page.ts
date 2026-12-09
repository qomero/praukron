import { checkUser } from "@/lib/auth";
import { libVersion } from "@/lib";

export function renderPage(name: string): string {
  return checkUser(name) ? libVersion() : "";
}
