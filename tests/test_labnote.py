"""Unit and end-to-end tests for git-labnote."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from labnote.adapters import load_session, parse_claude_code, parse_codex, parse_generic
from labnote.cli import main as cli_main
from labnote.redact import redact_text, scan_leaks


class RedactionTests(unittest.TestCase):
    def test_scrubs_secrets_emails_paths_ips_and_custom(self) -> None:
        raw = (
            "key=sk-ant-api03-TESTFAKEKEY0123456789ABCDEF "
            "gh=ghp_ABCDEFGHIJ1234567890KLMNOP "
            "hdr='Bearer mysecrettokenvalue123456' "
            "email=alice@university.edu "
            "mac=/Users/alice/data/file.csv "
            "lin=/home/bob/work "
            "win=C:\\Users\\carol\\notes.txt "
            "ip=198.51.100.77 "
            "local=127.0.0.1 "
            "tag=INTERNAL_PROJ_994"
        )
        redacted, counts = redact_text(raw, extra_patterns=[r"INTERNAL_PROJ_[0-9]+"])
        self.assertGreaterEqual(counts["secrets"], 3)
        self.assertEqual(counts["emails"], 1)
        self.assertEqual(counts["paths"], 3)
        self.assertEqual(counts["ips"], 1)
        self.assertEqual(counts["custom"], 1)
        self.assertIn("127.0.0.1", redacted)
        self.assertEqual(scan_leaks(redacted, extra_patterns=[r"INTERNAL_PROJ_[0-9]+"]), [])

    def test_scan_leaks_detects_unredacted_secret(self) -> None:
        leaks = scan_leaks("leak sk-proj-ABCDEFGHIJKLMNOPQRSTUVWXYZ1234 and /Users/mallory/secret.txt")
        self.assertTrue(any("secret" in h for h in leaks))
        self.assertTrue(any("path" in h for h in leaks))

    def test_shield_profile_scrubs_opsec_identifiers(self) -> None:
        raw = (
            "Drop via http://vww6ybal4bd7szmgncyruucpgfkqahzddi37ktceo3ah7ngmcopnpyyd.onion/upload "
            "PGP: 4A2F 8C19 B7E3 9012 D456 789A BCDE F012 3456 7890 "
            "contact @source_k:matrix.secure-press.org or signal: @port_clerk_88 "
            "phone +380 44 555 0199 met near 48.4647, 35.0462 "
            "relay 2001:db8:85a3::8a2e:370:7334 local ::1 "
            "key -----BEGIN OPENSSH PRIVATE KEY----- "
            "and /Users/editor/leaks/SOURCE_HARBOR_09.csv"
        )
        redacted, counts = redact_text(raw, extra_patterns=[r"SOURCE_HARBOR_[0-9]+"], profile="shield")
        self.assertGreaterEqual(counts["opsec"], 7)
        self.assertEqual(counts["ips"], 1)
        self.assertEqual(counts["paths"], 1)
        self.assertEqual(counts["custom"], 1)
        self.assertIn("::1", redacted)
        self.assertNotIn(".onion", redacted)
        self.assertNotIn("4A2F 8C19", redacted)
        self.assertNotIn("matrix.secure-press.org", redacted)
        self.assertNotIn("port_clerk_88", redacted)
        self.assertNotIn("+380 44 555 0199", redacted)
        self.assertNotIn("48.4647", redacted)
        self.assertNotIn("BEGIN OPENSSH", redacted)
        self.assertEqual(scan_leaks(redacted, extra_patterns=[r"SOURCE_HARBOR_[0-9]+"], profile="shield"), [])

    def test_shield_verify_blocks_raw_agent_dir(self) -> None:
        sample = Path(__file__).resolve().parent.parent / "examples" / "sample_claude_session.jsonl"
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "press-desk"
            repo.mkdir()
            subprocess.run(["git", "-C", str(repo), "init"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "desk@example.org"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "Desk"], check=True)
            (repo / "analysis.py").write_text("print('ok')\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-m", "Add procurement audit"], check=True, capture_output=True)
            self.assertEqual(cli_main(["init", "--repo", str(repo), "--profile", "shield", "--pre-commit"]), 0)
            self.assertTrue((repo / ".git" / "hooks" / "pre-commit").is_file())
            self.assertEqual(cli_main(["capture", "--repo", str(repo), "--session", str(sample)]), 0)
            self.assertEqual(cli_main(["verify", "--repo", str(repo)]), 0)
            (repo / ".specstory").mkdir()
            self.assertEqual(cli_main(["verify", "--repo", str(repo)]), 1)


class AdapterTests(unittest.TestCase):
    def test_parse_claude_code_extracts_models_and_files(self) -> None:
        sample = Path(__file__).resolve().parent.parent / "examples" / "sample_claude_session.jsonl"
        sess = parse_claude_code(sample)
        self.assertEqual(sess.agent, "claude-code")
        self.assertEqual(sess.session_id, "sess-climate-001")
        self.assertIn("claude-sonnet-5-5", sess.models)
        self.assertIn("/Users/alice/projects/boreal-temp/src/anomalies.py", sess.files_touched)
        self.assertIn("/Users/alice/projects/boreal-temp/src/config.py", sess.files_touched)
        self.assertEqual(load_session(sample).agent, "claude-code")

    def test_parse_codex_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "codex.jsonl"
            lines = [
                json.dumps({"type": "session_meta", "timestamp": "2026-12-19T10:00:00Z", "payload": {"id": "cx-1", "cwd": "/tmp/repo", "model": "gpt-6-sol", "git": {"branch": "feat/model"}}}),
                json.dumps({"type": "response_item", "timestamp": "2026-12-19T10:01:00Z", "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Use Welch t-test instead of pooled variance."}]}}),
                json.dumps({"type": "response_item", "timestamp": "2026-12-19T10:01:30Z", "payload": {"type": "custom_tool_call", "name": "apply_patch", "input": "*** Update File: analysis/stats.py\n+import scipy"}}),
                json.dumps({"type": "event_msg", "timestamp": "2026-12-19T10:02:00Z", "payload": {"type": "agent_message", "message": "I switched to Welch t-test and skipped equal-variance pooling."}}),
            ]
            p.write_text("\n".join(lines) + "\n", encoding="utf-8")
            sess = load_session(p)
            self.assertEqual(sess.agent, "codex-cli")
            self.assertEqual(sess.session_id, "cx-1")
            self.assertEqual(sess.models, ["gpt-6-sol"])
            self.assertIn("analysis/stats.py", sess.files_touched)
            self.assertEqual(parse_codex(p).git_branch, "feat/model")

    def test_parse_generic_json_and_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            jp = Path(tmp) / "chat.json"
            jp.write_text(json.dumps({
                "agent": "cursor",
                "model": "claude-opus-5-5",
                "turns": [
                    {"role": "user", "text": "Switch binning to quantile edges.", "files_touched": ["bins.py"]},
                    {"role": "assistant", "text": "Used quantile edges instead of fixed widths."},
                ],
            }), encoding="utf-8")
            jsess = parse_generic(jp)
            self.assertEqual(jsess.agent, "cursor")
            self.assertEqual(jsess.files_touched, ["bins.py"])

            mp = Path(tmp) / "cursor_export.md"
            mp.write_text(
                "Model: gemini-4-neon\n\n### User\nNormalize counts by library size.\n\n### Cursor\nI used median-of-ratios and rejected raw TPM.\n",
                encoding="utf-8",
            )
            msess = load_session(mp)
            self.assertEqual(msess.agent, "cursor")
            self.assertEqual(msess.models, ["gemini-4-neon"])
            self.assertEqual(len(msess.turns), 2)


class EndToEndCliTests(unittest.TestCase):
    def test_init_capture_verify_disclosure_in_temp_git_repo(self) -> None:
        sample = Path(__file__).resolve().parent.parent / "examples" / "sample_claude_session.jsonl"
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "study-repo"
            repo.mkdir()
            subprocess.run(["git", "-C", str(repo), "init"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "dev@example.edu"], check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "Dev"], check=True)
            (repo / "src").mkdir()
            (repo / "src" / "anomalies.py").write_text("print('ok')\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
            subprocess.run(["git", "-C", str(repo), "commit", "-m", "Add anomaly pipeline"], check=True, capture_output=True)

            self.assertEqual(cli_main(["init", "--repo", str(repo), "--hook"]), 0)
            self.assertTrue((repo / ".git" / "hooks" / "post-commit").is_file())

            self.assertEqual(cli_main(["capture", "--repo", str(repo), "--session", str(sample)]), 0)
            self.assertEqual(cli_main(["verify", "--repo", str(repo)]), 0)
            self.assertEqual(cli_main(["disclosure", "--repo", str(repo)]), 0)
            self.assertEqual(
                cli_main([
                    "cff",
                    "--repo",
                    str(repo),
                    "--write",
                    "--author-given",
                    "Alice",
                    "--author-family",
                    "Example",
                ]),
                0,
            )
            cff_text = (repo / "CITATION.cff").read_text(encoding="utf-8")
            self.assertIn("cff-version: 1.2.0", cff_text)
            self.assertIn("FAIR4RS", cff_text)
            self.assertIn("RO-Crate", cff_text)
            self.assertIn('family-names: "Example"', cff_text)
            self.assertEqual(scan_leaks(cff_text), [])

            crate = json.loads((repo / "ro-crate-metadata.json").read_text(encoding="utf-8"))
            self.assertEqual(crate["@context"], "https://w3id.org/ro/crate/1.1/context")
            types = {e["@type"] if isinstance(e["@type"], str) else tuple(e["@type"]) for e in crate["@graph"]}
            self.assertIn("CreativeWork", types)
            self.assertIn("Dataset", types)
            self.assertIn("CreateAction", types)
            self.assertIn("SoftwareApplication", types)
            self.assertIn(("File", "SoftwareSourceCode"), types)

            prov_text = (repo / "PROVENANCE.md").read_text(encoding="utf-8")
            self.assertNotIn("TESTFAKEKEY", prov_text)
            self.assertNotIn("alice.researcher@example.edu", prov_text)
            self.assertNotIn("/Users/alice", prov_text)
            self.assertNotIn("198.51.100.42", prov_text)
            self.assertIn("[ ] Human verified", prov_text)

            # Injecting a fake leak must cause verify to fail non-zero.
            (repo / "PROVENANCE.md").write_text(prov_text + "\nemail leak bob@secret.org\n", encoding="utf-8")
            self.assertEqual(cli_main(["verify", "--repo", str(repo)]), 1)

    def test_disclosure_includes_joss_ropensci_checklist(self) -> None:
        from labnote.export import render_disclosure
        from labnote.extract import DecisionEntry

        entry = DecisionEntry(
            id="abc123",
            commit_sha="deadbee",
            commit_subject="Add regression",
            recorded_at="2026-12-20T00:00:00Z",
            agents=["claude-code"],
            models=["claude-sonnet-5-5"],
            files_changed=["model.py"],
            intent_summary="Fit model",
            key_decisions=["Used Huber loss."],
            alternatives_rejected=["Skipped OLS."],
            redaction_counts={"secrets": 1, "emails": 0, "paths": 0, "ips": 0, "custom": 0},
            human_verified=True,
        )
        out = render_disclosure([entry], "demo-repo")
        self.assertIn("JOSS / rOpenSci reviewer checklist", out)
        self.assertIn("FAIR4RS", out)
        self.assertIn("1/1 entries signed off", out)


if __name__ == "__main__":
    unittest.main()
