// Which of the container's two addresses a request is for, or null. Anything else is answered by the
// Worker itself and never wakes the container.
export function route(request) {
  const { pathname } = new URL(request.url);
  if (request.method === "POST" && pathname === "/score") return "score";
  if (request.method === "GET" && pathname === "/health") return "health";
  return null;
}
