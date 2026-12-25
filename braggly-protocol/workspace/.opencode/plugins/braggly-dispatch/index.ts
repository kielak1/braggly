import { spawn } from "node:child_process"
import { realpathSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { Plugin } from "@opencode/plugin"

const MAX_OUTPUT = 1_000_000
const TIMEOUT_MS = 190_000
const PLUGIN_FILE = realpathSync(fileURLToPath(import.meta.url))
const ROOT = path.resolve(path.dirname(PLUGIN_FILE), "../../..")
const TRIGGER = path.join(ROOT, "scripts", "braggly-brao-trigger.py")
const ALIAS = "brao"

function isAliasCandidate(event: any): boolean {
  const prompt = event?.prompt
  if (typeof prompt?.text !== "string" || prompt.text !== ALIAS) return false
  if (Array.isArray(prompt.files) && prompt.files.length > 0) return false
  if (Array.isArray(prompt.agents) && prompt.agents.length > 0) return false
  if (Array.isArray(prompt.skills) && prompt.skills.length > 0) return false
  return true
}

function prepare(root: string, sessionID: string, message: string): Promise<any> {
  return new Promise((resolve, reject) => {
    const child = spawn(
      "python3",
      [TRIGGER, "--root", root, "--message", message, "--session-id", sessionID],
      { cwd: root, stdio: ["ignore", "pipe", "pipe"] },
    )
    let stdout = ""
    let stderr = ""
    let settled = false

    const finish = (error?: Error, value?: any) => {
      if (settled) return
      settled = true
      clearTimeout(timer)
      if (error) reject(error)
      else resolve(value)
    }

    const timer = setTimeout(() => {
      child.kill("SIGTERM")
      finish(new Error("Przekroczenie czasu pobierania/walidacji dyspozycji Braggly."))
    }, TIMEOUT_MS)

    child.stdout.setEncoding("utf8")
    child.stderr.setEncoding("utf8")
    child.stdout.on("data", (chunk: string) => {
      stdout += chunk
      if (stdout.length > MAX_OUTPUT) {
        child.kill("SIGTERM")
        finish(new Error("Odpowiedź CLI protokołu Braggly przekroczyła limit rozmiaru."))
      }
    })
    child.stderr.on("data", (chunk: string) => {
      stderr += chunk
      if (stderr.length > MAX_OUTPUT) {
        child.kill("SIGTERM")
        finish(new Error("Diagnostyka CLI protokołu Braggly przekroczyła limit rozmiaru."))
      }
    })
    child.on("error", (error) => finish(error))
    child.on("close", (code) => {
      if (settled) return
      if (code !== 0) {
        finish(new Error(stderr.trim() || `CLI protokołu Braggly zakończyło się kodem ${code}.`))
        return
      }
      try {
        finish(undefined, JSON.parse(stdout))
      } catch {
        finish(new Error("CLI protokołu Braggly nie zwróciło poprawnego JSON."))
      }
    })
  })
}

export default Plugin.define({
  id: "braggly.dispatch",
  async setup(ctx) {
    const location = ctx.location?.project?.canonical || ctx.location?.directory
    if (!location) throw new Error("Plugin braggly.dispatch nie otrzymał katalogu projektu.")
    const root = path.resolve(location)
    if (root !== ROOT) {
      throw new Error(
        `Plugin braggly.dispatch działa w katalogu ${root}, a wymaga workspace ${ROOT}.`,
      )
    }

    // Rejestracja jest pasywna. Żadne zapytanie do GitHub, Git ani claim nie
    // odbywa się przy starcie TUI; dopiero prompt `brao` uruchamia trigger.
    await ctx.session.hook("prompt", async (event: any) => {
      if (!isAliasCandidate(event)) return
      try {
        const prepared = await prepare(root, event.sessionID, event.prompt.text)
        if (!prepared.matched) return
        event.prompt.text = prepared.prompt
        event.metadata = {
          ...event.metadata,
          bragglyDispatch: {
            dispatchID: prepared.dispatch_id,
            claimID: prepared.claim_id,
            issue: prepared.issue,
            resumed: Boolean(prepared.resumed),
          },
        }
      } catch (error) {
        const message = error instanceof Error ? error.message : String(error)
        throw new Error(
          `Komenda ${event.prompt.text} zatrzymana przed przekazaniem do modelu: ${message}`,
        )
      }
    })
  },
})
