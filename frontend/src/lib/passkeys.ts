import {
  finishPasskeyLogin,
  finishPasskeyRegistration,
  startPasskeyLogin,
  startPasskeyRegistration,
  type AuthBundle,
  type Passkey,
} from "@/lib/api/auth";

function toBase64Url(value: ArrayBuffer): string {
  const bytes = new Uint8Array(value);
  let binary = "";
  bytes.forEach((byte) => {
    binary += String.fromCharCode(byte);
  });
  return btoa(binary).replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
}

function fromBase64Url(value: string): ArrayBuffer {
  const normalized = value.replaceAll("-", "+").replaceAll("_", "/");
  const padded = normalized.padEnd(normalized.length + ((4 - (normalized.length % 4)) % 4), "=");
  const binary = atob(padded);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) {
    bytes[index] = binary.charCodeAt(index);
  }
  return bytes.buffer;
}

function assertWebAuthn(): void {
  if (typeof window === "undefined" || !window.PublicKeyCredential) {
    throw new Error("This browser does not support passkeys.");
  }
}

function creationOptions(raw: Record<string, unknown>): PublicKeyCredentialCreationOptions {
  const user = raw.user as Record<string, unknown>;
  const exclude = (raw.excludeCredentials as Array<Record<string, unknown>> | undefined) ?? [];
  return {
    ...(raw as unknown as PublicKeyCredentialCreationOptions),
    challenge: fromBase64Url(String(raw.challenge)),
    user: {
      ...(user as unknown as PublicKeyCredentialUserEntity),
      id: fromBase64Url(String(user.id)),
    },
    excludeCredentials: exclude.map((item) => ({
      ...(item as unknown as PublicKeyCredentialDescriptor),
      id: fromBase64Url(String(item.id)),
    })),
  };
}

function requestOptions(raw: Record<string, unknown>): PublicKeyCredentialRequestOptions {
  const allow = (raw.allowCredentials as Array<Record<string, unknown>> | undefined) ?? [];
  return {
    ...(raw as unknown as PublicKeyCredentialRequestOptions),
    challenge: fromBase64Url(String(raw.challenge)),
    allowCredentials: allow.map((item) => ({
      ...(item as unknown as PublicKeyCredentialDescriptor),
      id: fromBase64Url(String(item.id)),
    })),
  };
}

export function passkeysSupported(): boolean {
  return typeof window !== "undefined" && Boolean(window.PublicKeyCredential);
}

export async function createPasskey(password: string, name: string): Promise<Passkey> {
  assertWebAuthn();
  const { challenge_id, options } = await startPasskeyRegistration(password);
  const credential = (await navigator.credentials.create({
    publicKey: creationOptions(options),
  })) as PublicKeyCredential | null;
  if (!credential) {
    throw new Error("Passkey registration was cancelled.");
  }
  const response = credential.response as AuthenticatorAttestationResponse;
  return finishPasskeyRegistration({
    challenge_id,
    name,
    credential: {
      id: credential.id,
      rawId: toBase64Url(credential.rawId),
      type: credential.type,
      authenticatorAttachment: credential.authenticatorAttachment,
      clientExtensionResults: credential.getClientExtensionResults(),
      response: {
        clientDataJSON: toBase64Url(response.clientDataJSON),
        attestationObject: toBase64Url(response.attestationObject),
        transports: response.getTransports?.() ?? [],
      },
    },
  });
}

export async function signInWithPasskey(
  email: string,
  organizationSlug?: string,
): Promise<AuthBundle> {
  assertWebAuthn();
  const { challenge_id, options } = await startPasskeyLogin({
    email,
    organization_slug: organizationSlug || undefined,
  });
  const credential = (await navigator.credentials.get({
    publicKey: requestOptions(options),
  })) as PublicKeyCredential | null;
  if (!credential) {
    throw new Error("Passkey sign-in was cancelled.");
  }
  const response = credential.response as AuthenticatorAssertionResponse;
  return finishPasskeyLogin({
    challenge_id,
    credential: {
      id: credential.id,
      rawId: toBase64Url(credential.rawId),
      type: credential.type,
      authenticatorAttachment: credential.authenticatorAttachment,
      clientExtensionResults: credential.getClientExtensionResults(),
      response: {
        clientDataJSON: toBase64Url(response.clientDataJSON),
        authenticatorData: toBase64Url(response.authenticatorData),
        signature: toBase64Url(response.signature),
        userHandle: response.userHandle ? toBase64Url(response.userHandle) : null,
      },
    },
  });
}
