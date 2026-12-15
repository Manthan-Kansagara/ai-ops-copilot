import { apiRequest } from "@/api/client";
import type {
  LoginInput,
  RegisterInput,
  TokenResponse,
  UserResponse,
} from "@/api/types";

export function loginRequest(input: LoginInput): Promise<TokenResponse> {
  return apiRequest<TokenResponse>("/api/v1/auth/login", {
    method: "POST",
    body: input,
    retryOnUnauthorized: false,
  });
}

export function registerRequest(input: RegisterInput): Promise<UserResponse> {
  return apiRequest<UserResponse>("/api/v1/auth/register", {
    method: "POST",
    body: input,
    retryOnUnauthorized: false,
  });
}

export function refreshTokenRequest(): Promise<TokenResponse> {
  return apiRequest<TokenResponse>("/api/v1/auth/refresh", {
    method: "POST",
    retryOnUnauthorized: false,
  });
}

export function logoutRequest(): Promise<void> {
  return apiRequest<void>("/api/v1/auth/logout", {
    method: "POST",
    retryOnUnauthorized: false,
  });
}

export function fetchCurrentUser(token: string): Promise<UserResponse> {
  return apiRequest<UserResponse>("/api/v1/auth/me", { token });
}
