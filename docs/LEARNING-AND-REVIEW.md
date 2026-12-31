# Concept teaching, approval-based reviews and practical exercises

Web 1.23 adds the approved learner designs and a separate proposal workflow.

## Stories

New drafts teach the concept through the character's experience, including why it
matters and how to use it. Definitions and distinctions between tools or options
are included when relevant. Both levels have editable ConceptTeaching notes:
Meaning, Why, How and Differences. Lower Level uses brief concrete explanations.
The first story screen includes these notes with recorded narration. Level 1
story playback now selects Level 1 text and its matching audio.

Existing stories are retained. To improve one, open Review & updates, select
Story, describe what needs teaching and send it to the CLI. Preview both levels
before approving. Automated structure and word limits do not replace educator
review of whether the explanations are accurate and suitable.

## Review & updates

1. Select an activity, describe the problem and choose the sections that may change.
2. Attach screenshots if useful, then select **Send to Codex CLI**. The signed-in
   host runner must be running; requests remain queued while it is offline.
3. The page retrieves the validated proposal automatically. The main activity and
   its images are kept while the proposal is awaiting approval.
4. Compare proposed text and open the story and exercise previews. Changed audio
   is not generated until after approval; only matching existing recordings play.
5. Choose **Approve and apply**, **Reject proposal**, or **Request another correction**.

Approval is bound to the reviewed proposal hash and revision. Newer edits or image
changes on the main activity block approval rather than being overwritten. A
rejected proposal cannot subsequently be approved. The existing activity history
captures the approved content change. Screenshot evidence never grants permission
to edit protected sections. Copy/paste is no longer the primary review workflow.

## Practical exercise types

- **branch / portrait**: meaningful scenario actions with short consequences. Lower
  Level has two or three decision stages and two actions per stage. UpperItems may
  provide a longer upper-level path of up to six decisions with up to three actions.
  A wrong action stays at the current decision. The question WAV includes every
  choice. Activating a choice plays its own WAV before the feedback WAV.
- **browser / bookmarks**: save a fictional page, leave it, open Bookmarks and find
  it again. No external browsing, accounts or credentials are involved.
- **allocate / pots**: distribute money notes into named pots with reachable target
  amounts, including an eventual savings goal when relevant.

The existing interaction types remain available. Generation chooses mechanics for
the title and varies the combination. The introduction alternates among a mission,
journey passport and practical studio; recent reservations help avoid repetition
when creating a batch.

## Character reactions, rewards and audio

Branching uses bundled fictional male and female photographic guides. The three
poses are talking/open hand, happy/thumbs-up and gently disappointed/hands clasped.
The image sheet is approximately 75 KB as JPEG, embedded in exports for offline use.
The guide can be named for the scenario; Actor explicitly selects the portrait.

Successful decisions and tasks award ten points and one skill token once. Retry
attempts do not subtract points, and replaying a completed task cannot farm rewards.
Rewards appear centrally, then move into their counters. All six completed stages
trigger confetti; reduced-motion preferences suppress travel and confetti.
LMS completion continues to use the six completed stages, independently of the
game's point and token totals. Reward IDs are saved with SCORM resume data.

All narration uses the tool's existing recorded WAV generation. The runtime does
not use browser speech synthesis. New or changed clips appear in Audio for the
existing queue and saved voice profile. Existing WAVs and keys are preserved;
activities using the new intro/teaching/scenario format need their new clips recorded first. Older activities do not acquire a new intro-audio job merely from installing this update.

## Validation

Offline Python tests cover decision topology, level limits, reachable allocations,
audio clip coverage and review approval/staleness/tampering. The browser test uses
synthetic silence to check actual Audio playback order, retry gates, character
reactions, bookmarks, money pots, once-only rewards, mobile layout and both story
levels. It does not call an AI provider. Run:

```sh
python -m unittest discover
node --test tests/*.test.cjs
node tools/test_learning_worlds.cjs
```


## Exercise feedback sounds

Exercise previews and new HTML/SCORM exports embed the supplied success chime and wrong-answer buzzer. The sound effect must finish before spoken feedback begins; the order is based on the audio ended event, not a fixed delay. Branching keeps choice narration first, followed by the effect and then the spoken feedback. Stop, retry and navigation cancel pending speech. Listen again replays the same sequence.

No narration regeneration is needed. Re-export older activity packages to include the sounds; previously downloaded HTML is not changed. Story HTML is unaffected. If a browser blocks playback, the learner can tap Listen again.
