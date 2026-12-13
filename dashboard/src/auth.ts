import { createClient, type SupabaseClient } from "@supabase/supabase-js";

const RENEW_UNDER_SECONDS = 20 * 60;

let client: SupabaseClient | null = null;

function supabase(): SupabaseClient {
  client ??= createClient(
    import.meta.env.VITE_SUPABASE_URL as string,
    import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY as string,
  );
  return client;
}

export async function accessToken(): Promise<string | null> {
  const { data } = await supabase().auth.getSession();
  return data.session?.access_token ?? null;
}

/** The sign-in for work that goes on after the request, such as a turn of the
 * Copilot's: renewed first when it has less than 20 minutes left. */
export async function longAccessToken(): Promise<string | null> {
  const { data } = await supabase().auth.getSession();
  const { session } = data;
  if (!session) return null;
  const left = (session.expires_at ?? 0) - Date.now() / 1000;
  if (left >= RENEW_UNDER_SECONDS) return session.access_token;
  const renewed = await supabase().auth.refreshSession();
  if (renewed.error) throw renewed.error;
  return renewed.data.session?.access_token ?? null;
}

export async function signIn(email: string, password: string): Promise<void> {
  const { error } = await supabase().auth.signInWithPassword({
    email,
    password,
  });
  if (error) throw error;
}

export async function signOut(): Promise<void> {
  await supabase().auth.signOut();
}

export function onSessionChange(
  changed: (signedIn: boolean) => void,
): () => void {
  const { data } = supabase().auth.onAuthStateChange((_event, session) => {
    changed(session !== null);
  });
  return () => {
    data.subscription.unsubscribe();
  };
}
