/** The password policy of the API (domain/policies/password.py), checked live in the browser. */

const MIN_LENGTH = 8;
const MAX_BYTES = 72;

export type PasswordRule = {
  id: string;
  label: string;
  test: (password: string) => boolean;
};

const encoder = new TextEncoder();

export const PASSWORD_RULES: readonly PasswordRule[] = [
  {
    id: "min-length",
    label: "Pelo menos 8 caracteres",
    test: (password) => Array.from(password).length >= MIN_LENGTH,
  },
  // The API counts only ASCII letters as upper and lower case.
  { id: "uppercase", label: "Uma letra maiúscula (A–Z)", test: (password) => /[A-Z]/.test(password) },
  { id: "lowercase", label: "Uma letra minúscula (a–z)", test: (password) => /[a-z]/.test(password) },
  { id: "digit", label: "Um número", test: (password) => /\p{Nd}/u.test(password) },
  {
    id: "special",
    label: "Um caractere especial",
    // Anything that is neither a letter nor a digit, as in the API (underscore included).
    test: (password) => /[^\p{L}\p{N}]/u.test(password),
  },
  {
    id: "max-bytes",
    label: "Não muito longa (até 72 bytes)",
    test: (password) => encoder.encode(password).length <= MAX_BYTES,
  },
];

export function isPasswordValid(password: string): boolean {
  return PASSWORD_RULES.every((rule) => rule.test(password));
}
