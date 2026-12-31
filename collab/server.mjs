/**
 * Optional Hocuspocus + Yjs CRDT WebSocket server (v0.9 scaffold).
 *
 * Run only when deploying character-by-character live editing across the internet:
 *   cd collab && npm install && npm start
 *
 * Room naming convention: "<project_name>::<relative_file_path>"
 * Authentication checks the share token against the Python TeXFast Studio API.
 */
import { Server } from "@hocuspocus/server";

const PORT = Number(process.env.TEXFAST_COLLAB_PORT || 1234);
const STUDIO_API = (process.env.TEXFAST_STUDIO_API || "http://127.0.0.1:8765").replace(/\/$/, "");

const server = Server.configure({
  port: PORT,
  async onAuthenticate({ documentName, token }) {
    const [project] = String(documentName || "").split("::");
    if (!project) {
      throw new Error("Invalid room name.");
    }
    const cleanToken = String(token || "").trim();
    if (!cleanToken) {
      throw new Error("Share token is required.");
    }
    const qs = `?share=${encodeURIComponent(cleanToken)}`;
    const res = await fetch(`${STUDIO_API}/api/project/${encodeURIComponent(project)}/collab${qs}`);
    if (!res.ok) {
      throw new Error("Unauthorized or revoked share link.");
    }
    const info = await res.json();
    const readOnly = info.role === "viewer" || info.role === "reviewer";
    return { role: info.role, readOnly };
  },
});

server.listen().then(() => {
  console.log(`TeXFast Hocuspocus CRDT server listening on ws://127.0.0.1:${PORT}`);
});
