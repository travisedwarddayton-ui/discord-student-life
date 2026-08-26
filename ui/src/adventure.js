// The Adventure: a map you move through, and scenes you play.
//
// Modelled on Langly, whose two good ideas are worth stating plainly because
// they are what this replaces:
//
//   1. Progress is a PLACE, not a percentage. A winding path with numbered
//      stops, the one you are on lit up, the ones ahead locked. A bar chart
//      says "34% done"; a path says "you are here, and that is next".
//   2. The answer is BUILT, not picked. Multiple choice always feels like a
//      test because the answer is already on screen and you are eliminating.
//      Assembling it from tiles is doing something.
//
// And one they do that costs nothing to copy: the teaching panel stays open
// the whole time. You are not being tested on recall, you are being asked to
// use something that is in front of you.
//
// Nothing here knows what certification it is drawing. Seasons, episodes and
// stops come from the board, which came from an uploaded exam guide.

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))

// A stop is worth playing when it has questions. Ordering is the guide's own,
// so "locked" means "later in the exam guide" rather than a judgement we made.
export function seasons(board) {
  return board.domains.map((d, i) => ({
    index: i, name: d.domain, weight: d.weight,
    cleared: d.cleared, quests: d.quests, objectives: d.objectives,
    progress: d.progress,
  }))
}

// --- the map ----------------------------------------------------------------

const STOP_GAP = 132          // vertical distance between stops
const SWING = 0.34            // how far the path wanders from centre

/** A gentle serpentine through the stops, drawn bottom to top so the next one
 *  is always above you and the finished ones fall away behind. */
export function trailPath(stops, width, height) {
  const pts = stops.map((_, i) => {
    const t = i / Math.max(1, stops.length - 1)
    return {
      x: width / 2 + Math.sin(i * 1.15) * width * SWING,
      y: height - 90 - i * STOP_GAP,
    }
  })
  let d = ''
  pts.forEach((p, i) => {
    if (i === 0) { d += `M ${p.x} ${p.y}`; return }
    const prev = pts[i - 1]
    const midY = (prev.y + p.y) / 2
    d += ` C ${prev.x} ${midY}, ${p.x} ${midY}, ${p.x} ${p.y}`
  })
  return { d, pts }
}

export function drawMap(episode, stops, done) {
  const width = 620
  const height = Math.max(520, stops.length * STOP_GAP + 220)
  const { d, pts } = trailPath(stops, width, height)

  // The first stop that is not finished is where you are; everything past it
  // is locked. Sequence is the guide's, and being able to see what is coming
  // without being able to skip to it is most of why one more feels worth it.
  const hereIndex = stops.findIndex((s) => !done.has(s.objective_id))
  const nodes = stops.map((s, i) => {
    const p = pts[i]
    const state = done.has(s.objective_id) ? 'done'
      : i === hereIndex ? 'here'
      : i < hereIndex ? '' : 'locked'
    const label = s.title.length > 34 ? s.title.slice(0, 33) + '…' : s.title
    return `<g class="node ${state}" data-objective="${esc(s.objective_id)}"
                data-locked="${state === 'locked' ? 1 : 0}"
                transform="translate(${p.x},${p.y})">
        <circle class="disc" r="27"></circle>
        ${state === 'locked'
          ? '<text class="num" y="7">🔒</text>'
          : `<text class="num" y="7">${i + 1}</text>`}
        <rect class="tipbg" x="${-label.length * 3.4 - 8}" y="38"
              width="${label.length * 6.8 + 16}" height="20" rx="10"></rect>
        <text class="tip" y="52">${esc(label)}</text>
      </g>`
  }).join('')

  // Opened at the stop you are on, not at the top. A map that starts on the
  // locked part of the path shows you everything you cannot do yet.
  const hereY = pts[Math.max(0, hereIndex)]?.y ?? height
  return `<div class="map" data-focus="${Math.max(0, hereY - 320)}">
      <div class="banner">
        <div class="ep">Episode ${episode.index + 1} · ${episode.weight}% of the exam</div>
        <div class="nm display">${esc(episode.name)}</div>
      </div>
      <svg viewBox="0 0 ${width} ${height}" style="height:${height}px">
        <path class="trail" d="${d}"></path>
        ${nodes}
      </svg>
    </div>`
}

export function seasonBar(episodes, current) {
  const pips = episodes.map((_, i) =>
    `<i class="${i <= current ? 'on' : ''}"></i>`).join('')
  const e = episodes[current]
  return `<div class="seasonbar">
      <div class="season">
        <button id="epPrev" ${current === 0 ? 'disabled' : ''}>‹</button>
        <span>Season 1 · ${esc(e.name)}</span>
        <button id="epNext" ${current >= episodes.length - 1 ? 'disabled' : ''}>›</button>
      </div>
      <div class="episode display">Episode ${current + 1}/${episodes.length}</div>
      <div class="pips">${pips}</div>
    </div>`
}

// --- a scene ----------------------------------------------------------------

/** Split an answer into the tiles you build it from, and pad the bank with
 *  decoys taken from the wrong options.
 *
 *  Word tiles rather than letters, because what a technical exam actually
 *  tests is the exact name: Amazon Kinesis Data Firehose, not Firehose. The
 *  decoys are the neighbouring services, so assembling the right one means
 *  knowing which service it was.
 */
export function tilesFor(quest) {
  // The server decides both, and deliberately never sends the answer: the
  // client knows how many slots to draw and what words are available, and
  // cannot tell which of them are right.
  return { slots: quest.slots || 1, bank: quest.bank || [] }
}

export function drawScene(quest, step, total, tiles, picked) {
  const slots = Array.from({ length: tiles.slots }, (_, i) =>
    `<div class="slot ${picked[i] ? 'filled' : ''}" data-slot="${i}">${
      esc(picked[i] || '')}</div>`).join('')
  const used = new Set(picked.filter(Boolean))
  const bank = tiles.bank.map((w, i) =>
    `<button class="tile ${used.has(w) && picked.includes(w) ? 'used' : ''}"
             data-tile="${i}" data-word="${esc(w)}">${esc(w)}</button>`).join('')
  const ready = picked.filter(Boolean).length === tiles.slots

  return `<div class="scene">
      <div class="play">
        <div class="steps">${Array.from({ length: total }, (_, i) =>
          `<i class="${i <= step ? 'on' : ''}"></i>`).join('')}</div>
        <div class="prompt-card">
          <div class="task display">Build the answer</div>
          <p class="ask">${esc(quest.prompt)}</p>
        </div>
        <div class="slots">${slots}</div>
        <div class="bank">${bank}</div>
        <button class="check display" id="checkBtn" ${ready ? '' : 'disabled'}>Check</button>
      </div>
      <aside class="teach" id="teach">
        <h3 class="display">Get it right</h3>
        <div class="card">
          <div class="obj">${esc(quest.domain)} · ${quest.weight}% of the exam</div>
          <div class="term">${esc(quest.objective)}</div>
          <div class="where">This is what the objective asks you to know.</div>
        </div>
        <div id="verdictSlot"></div>
        ${askBox()}
      </aside>
    </div>`
}

/** After marking: which step of the reasoning broke, then the sentence from the
 *  source that settles it, with the words that matter highlighted. This is the
 *  panel Langly fills with a dictionary entry; ours fills it with a diagnosis
 *  and a citation, which are the two things we have that they do not.
 *
 *  The diagnosis goes ABOVE the answer deliberately. Read the answer first and
 *  the mistake becomes "I picked the wrong box"; read the step first and it
 *  becomes "I classified this situation wrong", which is the lesson. And it is
 *  often empty — a question whose options are all the same kind of thing has no
 *  step to name — so the block disappears entirely rather than padding itself
 *  with an explanation nobody grounded. */
export function drawVerdict(quest, marked, stars, source) {
  const quote = source?.text || ''
  const span = marked.span || [0, 0]
  const before = esc(quote.slice(Math.max(0, span[0] - 140), span[0]))
  const hit = esc(quote.slice(span[0], span[1]))
  const after = esc(quote.slice(span[1], span[1] + 140))
  const steps = (marked.diagnosis || []).map(d => `
        <div class="broke">
          <div class="brokestep">${esc(d.says)}</div>
          <div class="brokeaxis">${esc(d.chose)} &rarr; ${esc(d.needed)}
            <span class="dim">on ${esc(d.axis)}</span></div>
        </div>`).join('')
  return `<div class="card">
      <div class="verdictline ${marked.correct ? 'right' : 'wrong'}">
        ${marked.correct ? 'Correct' : 'Not this time'}</div>
      ${steps}
      ${marked.correct
        ? `<div class="stars">${'★'.repeat(stars)}${'☆'.repeat(3 - stars)}</div>` : ''}
      <div class="term">${esc(marked.answer)}</div>
      <div class="quote">${marked.why ? esc(marked.why) : ''}</div>
    </div>
    <div class="card">
      <div class="where">${esc(source?.filename || 'the source')}${
        source?.page ? ` · p.${source.page}` : ''}</div>
      <div class="quote">${before}<mark>${hit}</mark>${after}</div>
    </div>
    <button class="nextbtn" id="nextScene">Next</button>`
}


// --- asking about the material ----------------------------------------------
// Answered by the same grounded graph as everything else, refusal gate
// included, so it declines rather than inventing when the shelf does not cover
// the question.
//
// Asking is never blocked, including on the question in front of you. Blocking
// it would make the chat useless exactly when it is most wanted, and a filter
// that tries to withhold one specific answer is brittle. Instead the attempt
// records that help was used, and help costs the third star. The tension
// becomes a signal rather than a rule to police.

export function askBox() {
  return `<div class="askbox">
      <label class="where" for="askInput">Ask about the material</label>
      <textarea id="askInput" rows="2"
        placeholder="What is this actually for?"></textarea>
      <div id="askOut" class="askout"></div>
    </div>`
}

export function drawAnswer(m) {
  if (m.failed) return `<div class="ans dim">Could not answer: ${esc(m.detail || '')}</div>`
  if (m.declined) {
    return `<div class="ans dim">${esc(m.answer)}</div>`
  }
  const cites = (m.citations || []).map((c) =>
    `<span class="cite">${esc(c.filename)} p.${c.page}</span>`).join('')
  return `<div class="ans">${esc(m.answer)}<div class="cites">${cites}</div></div>`
}
