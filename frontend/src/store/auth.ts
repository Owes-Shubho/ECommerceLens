import { create } from "zustand";

/**
 * Simple demo sign-in with one fixed account, checked in the browser.
 * It keeps casual visitors out of the demo; it is NOT real security: the credentials are part of
 * the JavaScript bundle and the analytics API itself is not protected. Real accounts (hashed
 * passwords, JWT) belong in the Express API with MongoDB.
 */
const DEMO_USER = "admin.login";
const DEMO_PASSWORD = "login.admin";
const KEY = "ecl-session";

function readSession(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

interface AuthState {
  user: string | null;
  login: (user: string, password: string) => boolean;
  logout: () => void;
}

export const useAuth = create<AuthState>((set) => ({
  user: readSession(),
  login: (user, password) => {
    if (user.trim() !== DEMO_USER || password !== DEMO_PASSWORD) return false;
    try {
      localStorage.setItem(KEY, DEMO_USER);
    } catch {
      /* private mode: stay signed in for this tab only */
    }
    set({ user: DEMO_USER });
    return true;
  },
  logout: () => {
    try {
      localStorage.removeItem(KEY);
    } catch {
      /* nothing stored */
    }
    set({ user: null });
  },
}));
