export function getControlApiUrl(): string {
  return (
    process.env.NEXT_PUBLIC_CONTROL_API_URL || "http://127.0.0.1:8000"
  );
}
