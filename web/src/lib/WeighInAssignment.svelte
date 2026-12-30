<script>
  import Modal from "./Modal.svelte";
  import { postJSON, fmtLbs } from "./api.js";
  import { catName } from "./cats.js";
  import { untrack } from "svelte";

  let { pets, reading = null, onClose, onSaved } = $props();
  let target = $state(untrack(() => reading?.assignment_overridden ? (reading.pet_id ?? "") : "automatic"));
  let start = $state("");
  let end = $state("");
  let minWeight = $state("");
  let maxWeight = $state("");
  let preview = $state(null);
  let busy = $state(false);
  let error = $state("");
  const selection = $derived({ pet_id: target === "automatic" ? null : target || null, undo: target === "automatic" });
  const filters = $derived({ ...selection, start, end, min_weight: Number(minWeight), max_weight: Number(maxWeight) });

  async function submit(apply = false) {
    busy = true;
    error = "";
    try {
      if (reading) {
        await postJSON(`/api/weigh-ins/${reading.id}/assignment`, selection);
      } else {
        if (!start || !end || minWeight == null || maxWeight == null || minWeight === "" || maxWeight === "") {
          throw new Error("Enter both UTC dates and both weight bounds.");
        }
        const result = await postJSON(`/api/weigh-in-assignments/${apply ? "apply" : "preview"}`, {
          ...filters, ...(apply ? { preview_token: preview.preview_token } : {}),
        });
        if (!apply) {
          preview = result;
          return;
        }
      }
      await onSaved();
      onClose();
    } catch (err) {
      error = err.message;
      if (apply) preview = null;
    } finally {
      busy = false;
    }
  }
</script>

<Modal title={reading ? "Assign weigh-in" : "Bulk cat assignment"} {onClose}>
  <p class="hint">Corrections change identity only. Measured weights and original Whisker records are kept. Use Automatic to undo an override.</p>
  {#if reading}
    <p>{new Date(reading.timestamp).toLocaleString()} · {fmtLbs(reading.weight_lbs)} · {catName(pets, reading.pet_id)}</p>
  {:else}
    <div class="bounds">
      <label>From (UTC, inclusive)<input type="date" bind:value={start} disabled={busy} oninput={() => preview = null} /></label>
      <label>Through (UTC, inclusive)<input type="date" bind:value={end} disabled={busy} oninput={() => preview = null} /></label>
      <label>Minimum lbs (inclusive)<input type="number" min="0" step="any" bind:value={minWeight} disabled={busy} oninput={() => preview = null} /></label>
      <label>Maximum lbs (inclusive)<input type="number" min="0" step="any" bind:value={maxWeight} disabled={busy} oninput={() => preview = null} /></label>
    </div>
  {/if}
  <div class="assignment">
    <label for="weigh-in-assignment-target">Assignment</label>
    <select id="weigh-in-assignment-target" bind:value={target} disabled={busy} onchange={() => preview = null}>
      <option value="automatic">Automatic (undo override)</option>
      <option value="">Unassigned (manual)</option>
      {#each pets as pet}<option value={pet.id}>{pet.name}</option>{/each}
    </select>
  </div>
  {#if error}<p class="panel-error" role="alert">{error}</p>{/if}
  {#if preview}
    <p>{preview.count} matching readings across all cats and robots, including invalid readings. Review before applying.</p>
    <div class="preview table-wrap">
      <table>
        <thead><tr><th>When</th><th>Robot</th><th>Measured weight</th><th>Current</th><th>Proposed</th></tr></thead>
        <tbody>
          {#each preview.readings as r}
            <tr><td>{new Date(r.timestamp).toLocaleString()}</td><td>{r.robot_id ?? "Legacy"}</td><td>{fmtLbs(r.weight_lbs)}{r.invalid ? " (invalid)" : ""}</td><td>{catName(pets, r.pet_id)}{r.assignment_overridden ? " (manual)" : ""}</td><td>{catName(pets, r.proposed_pet_id)}</td></tr>
          {/each}
        </tbody>
      </table>
    </div>
  {/if}
  <div class="buttons">
    <button class="btn" disabled={busy} onclick={() => submit(false)}>{reading ? "Save assignment" : "Preview readings"}</button>
    {#if !reading && preview}
      <button class="btn" disabled={busy || !preview.count} onclick={() => submit(true)}>Apply to {preview.count} readings</button>
    {/if}
  </div>
</Modal>

<style>
  .bounds { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1rem; margin: 1rem 0; }
  label { display: flex; flex-direction: column; gap: .4rem; }
  .assignment { display: flex; flex-direction: column; gap: .4rem; }
  input, select { font: inherit; padding: .5rem; }
  .preview { max-height: 45vh; overflow: auto; }
  .buttons { display: flex; gap: 1rem; margin-top: 1rem; }
</style>
