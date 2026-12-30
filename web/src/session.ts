import { createContext, useContext } from "react";
import type { SignedInUser } from "./types";

// Who is signed in, for components that show or hide admin-only controls. The API enforces every rule itself
// (app/auth.py); this only keeps the screen from offering buttons that would be refused.
export const SignedInContext = createContext<SignedInUser | null>(null);

export const useSignedIn = () => useContext(SignedInContext);
export const useIsAdmin = () => useContext(SignedInContext)?.role === "admin";
