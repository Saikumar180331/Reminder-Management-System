
import {
  createContext,
  useContext,
  useEffect,
  useState
} from "react";
import {
  apiFetch,
  clearCsrfToken,
  SESSION_EXPIRED_EVENT
} from "../services/apiClient";

const AuthContext = createContext();

const AUTH_URL = "/api/auth";

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [authLoading, setAuthLoading] = useState(true);

  useEffect(() => {
    const handleSessionExpired = () => {
      clearCsrfToken();
      setUser(null);
    };

    window.addEventListener(SESSION_EXPIRED_EVENT, handleSessionExpired);
    return () => {
      window.removeEventListener(SESSION_EXPIRED_EVENT, handleSessionExpired);
    };
  }, []);

  // VERIFY FLASK SESSION WHEN REACT STARTS
  useEffect(() => {
    let isMounted = true;

    const checkSession = async () => {
      try {
        const response = await apiFetch(
          `${AUTH_URL}/check-session`,
          {
            method: "GET",
            credentials: "include"
          }
        );

        const result = await response.json();

        if (!response.ok || !result.authenticated) {
          if (isMounted) {
            setUser(null);
          }

          return;
        }

        if (isMounted) {
          setUser(result.admin);
        }

      } catch (error) {
        console.error("Session verification error:", error);

        if (isMounted) {
          setUser(null);
        }

      } finally {
        if (isMounted) {
          setAuthLoading(false);
        }
      }
    };

    checkSession();

    return () => {
      isMounted = false;
    };
  }, []);

  // ADMIN REGISTRATION
  const register = async (
    email,
    password,
    confirmPassword
  ) => {
    try {
      const response = await apiFetch(
        `${AUTH_URL}/register`,
        {
          method: "POST",
          credentials: "include",
          headers: {
            "Content-Type": "application/json"
          },
          body: JSON.stringify({
            email: email.trim().toLowerCase(),
            password,
            confirm_password: confirmPassword
          })
        }
      );

      const result = await response.json();

      if (!response.ok) {
        return {
          success: false,
          message: result.message || "Registration failed."
        };
      }

      clearCsrfToken();

      return {
        success: true,
        message: result.message
      };

    } catch (error) {
      console.error("Registration error:", error);

      return {
        success: false,
        message: "Unable to connect to the server."
      };
    }
  };

  // ADMIN LOGIN
  const login = async (email, password, rememberMe) => {
    try {
      const response = await apiFetch(
        `${AUTH_URL}/login`,
        {
          method: "POST",
          credentials: "include",
          headers: {
            "Content-Type": "application/json"
          },
          body: JSON.stringify({
            email: email.trim().toLowerCase(),
            password,
            remember_me: Boolean(rememberMe)
          })
        }
      );

      const result = await response.json();

      if (!response.ok) {
        return {
          success: false,
          message: result.message || "Login failed."
        };
      }

      clearCsrfToken();

      const admin = result.admin;

      setUser(admin);

      return {
        success: true,
        message: result.message
      };

    } catch (error) {
      console.error("Login error:", error);

      return {
        success: false,
        message: error.message || "The login request could not be completed."
      };
    }
  };

  // ADMIN LOGOUT
  const logout = async () => {
    const response = await apiFetch(`${AUTH_URL}/logout`, {
      method: "POST",
      credentials: "include"
    });

    if (!response.ok) {
      const result = await response.json().catch(() => null);
      throw new Error(
        result?.message || `Logout failed (HTTP ${response.status}).`
      );
    }

    const sessionResponse = await apiFetch(`${AUTH_URL}/check-session`, {
      method: "GET",
      credentials: "include"
    });

    if (sessionResponse.status !== 401) {
      const result = await sessionResponse.json().catch(() => null);
      throw new Error(
        result?.authenticated
          ? "The server session is still active."
          : result?.message || "Unable to verify that the server session ended."
      );
    }

    clearCsrfToken();
    setUser(null);
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        setUser,
        authLoading,
        register,
        login,
        logout
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
