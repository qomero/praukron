import { checkUser } from "../lib/auth";

export function checkRelative(name: string): boolean {
  return checkUser(name);
}
