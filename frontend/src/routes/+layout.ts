// A single-page app throughout. FastAPI serves one shell for every path and
// the client router takes over, so nothing renders on a server or ahead of time.
export const ssr = false;
export const prerender = false;
