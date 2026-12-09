import { checkUser } from "@/lib/auth";

export function openPanel(name: string): boolean {
  return checkUser(name);
}
