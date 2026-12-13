# Update older Activities in batches

Open **Batch updates** in the sidebar and choose **New batch**. Each batch supports up to 50 older Lower Level Activities and follows the Cleaning Up After Myself pilot workflow.

1. Add the older **story folders** and **exercise folders**, or their ZIPs. Selecting a parent folder can add several Activities. Matching folder names are grouped; use **Pair unmatched folders** when names differ. The original packages remain in the batch's preserved source area. They are never overwritten. Do not include account credentials or unrelated private files.
2. Select the Activities and choose **Prepare Codex conversions**. Copy the batch prompt into your signed-in Codex, or use **Send to Codex runner** with your host runner running. No OpenAI API key is needed. Each request has its own originals, readable source summary, photos, format and unchanged validator. Existing source instructions and scripts are reference data, not executable instructions.
3. Converted Activities appear as separate Studio projects. Original title, character, events and photographs should be preserved; simple text, short instructions, concept practice, story reminders and current six-stage interactions are adapted by Codex. Read the conversion notes and review each project. An automated validator cannot establish teaching suitability or factual fidelity.
4. Choose the batch's Kokoro voice/speed and **Queue Kokoro audio**. This covers the converted story and exercise narration. Voice choices are saved on each queue entry, survive restarts, and do not change global preferences. Open the audio queue and resume when ready. Source recordings stay with the originals.
5. **Run checks** and open each Activity for educator review. Skill Focus placement, Skip on stages 1–5, modal feedback and responsive audio states come from the shared current players. No separate legacy players are exported.
6. **Export selected Activities**. Every export, including a draft, reruns the saved new-Activity content requirements and requires current scene images, Kokoro narration and WAVs. Final exports also require educator approval. A failed Activity is listed and skipped while valid Activities export. The batch ZIP includes individually named Activity ZIPs and a per-item checks report. Drafts are for educator review.

If conversion, audio or export needs attention, its source/request/project is retained. Retry only those items. Reopening or preparing a batch again reuses its requests. Interrupted checks/exports can be retried; prior downloads are retained. Check results describe the version tested; export always rechecks the latest saved version.

This feature converts legacy HTML/ZIP packages into the supported schema; it does not execute arbitrary game JavaScript or preserve a legacy game's custom code verbatim. Codex can adapt its teaching intent to the current supported interaction types. Review adaptations before learner use.

## Direct Rise web/SCORM uploads (1.15)

Use **Add Rise / SCORM ZIPs** to select either separate published Rise exports or one main ZIP containing independent Rise ZIPs. A main ZIP can also contain unpacked course folders. You do not need to unzip or pair each course yourself. Limits are 1 GB per uploaded main ZIP, 50 Activities per batch, four ZIP nesting levels and 3 GB/20,000 entries across expanded archives.

The importer reads recognized published Rise course data without executing scripts. It recovers inline story HTML, packaged exercise web objects, embedded/local pictures, audio files and available attachments. Native Rise process and question blocks are retained as structured conversion sources. A recovery report lists each course, recovered media, duplicate exports and failures. Different versions sharing a title stay separate. Identical recovered versions and repeated uploads are not added twice.

Remote-only stories, exercises or media cannot be extracted from an archive that does not contain them. Unsupported course formats and broken packages are reported and preserved; other valid courses continue. You can add original files and use **Pair unmatched folders** to complete a partially recovered course. The published package cannot recreate the private Rise authoring project or a remotely hosted video.

Original ZIPs remain preserved in the batch. Recovery does not start Codex or audio jobs. Continue with **Prepare Codex conversions** or **Send to Codex runner**, review the adapted content, queue Kokoro and use the existing strict export checks. Browser-synthesized speech is not an existing WAV recording; a story without packaged audio needs new Kokoro narration. Conversion still needs educator review.
