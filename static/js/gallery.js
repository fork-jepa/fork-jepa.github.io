(() => {
  const gallery = window.forkGallery;
  const replays = window.forkGalleryReplays;
  const player = document.getElementById('demo-image');
  const strip = document.getElementById('demo-scenes');
  const play = document.getElementById('demo-play');
  const pause = document.getElementById('demo-pause');
  const caption = document.getElementById('demo-caption');
  const title = document.getElementById('demo-title');
  const stepLabel = document.getElementById('demo-step');
  const progress = document.getElementById('demo-progress');
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const taskButtons = [...document.querySelectorAll('[data-task]')];
  const names = { lewm: 'LeWM', fork_jepa: 'Fork-JEPA', O: 'LeWM', F: 'Fork-JEPA', LpWM: 'LpWM' };
  const colors = { O: '#ad543b', F: '#007b65', LpWM: '#8057a2' };
  const finalHoldFrames = 10;
  const initialHoldMs = 350;
  let task = 'tworoom';
  let scene;
  let animation = null;
  let inView = !window.IntersectionObserver;

  function sceneLabel(example, index) {
    return example.file.includes('action_map') ? 'Trajectory overview' : 'Scene ' + (index + 1);
  }

  function displayedReplay(example) {
    const replay = replays[example.file];
    return { ...replay, models: replay.models.filter(model => model.key !== 'Z') };
  }

  function createPanel(name, width, height, model) {
    const panel = document.createElement('div');
    panel.className = 'demo-panel';
    const heading = document.createElement('h4');
    heading.textContent = name;
    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    canvas.setAttribute('role', 'img');
    canvas.setAttribute('aria-label', name + (model ? ' recorded execution' : ' reference image'));
    const header = document.createElement('div');
    header.className = 'demo-panel-header';
    header.append(heading);
    panel.append(header, canvas);

    let status;
    if (model) {
      status = document.createElement('p');
      status.className = 'demo-outcome';
      header.append(status);
    }
    return { panel, context: canvas.getContext('2d'), status };
  }

  function drawTile(context, atlas, [width, height, columns], index) {
    context.drawImage(atlas, index % columns * width, Math.floor(index / columns) * height,
      width, height, 0, 0, width, height);
  }

  function drawRegion(context, positions, index, goal, color) {
    const size = context.canvas.width;
    const inset = 12;
    const span = size - 2 * inset;
    const xy = ([x, y]) => [inset + x * span, inset + (1 - y) * span];
    const line = (x0, y0, x1, y1) => {
      context.beginPath();
      context.moveTo(x0, y0);
      context.lineTo(x1, y1);
      context.stroke();
    };
    const point = (position, radius, fill) => {
      context.fillStyle = fill;
      context.beginPath();
      context.arc(...xy(position), radius, 0, 2 * Math.PI);
      context.fill();
    };

    context.fillStyle = '#fff';
    context.fillRect(0, 0, size, size);
    context.fillStyle = '#f7f9fb';
    context.fillRect(inset, inset, span, span);
    context.strokeStyle = '#d7e0e8';
    context.lineWidth = 1;
    context.strokeRect(inset, inset, span, span);
    context.setLineDash([4, 4]);
    line(size / 2, inset, size / 2, size - inset);
    line(inset, size / 2, size - inset, size / 2);

    const [gx, gy] = xy(goal);
    context.strokeStyle = '#566678';
    context.beginPath();
    context.arc(gx, gy, 0.05 * span, 0, 2 * Math.PI);
    context.stroke();
    context.setLineDash([]);
    line(gx - 4, gy, gx + 4, gy);
    line(gx, gy - 4, gx, gy + 4);

    context.strokeStyle = color;
    context.lineWidth = 2;
    context.lineJoin = 'round';
    context.beginPath();
    context.moveTo(...xy(positions[0]));
    for (let i = 1; i <= index; i++) context.lineTo(...xy(positions[i]));
    context.stroke();
    point(positions[0], 2.5, '#354658');
    point(positions[index], 4.5, color);
  }

  function renderFrame() {
    const { data, atlas, panels, lastStep, stride, frame } = scene;
    const step = Math.min(frame * stride, lastStep);
    stepLabel.textContent = `${step === lastStep ? 'Final step' : 'Physical step'} ${step} / ${lastStep}`;
    progress.value = step;
    data.models.forEach((model, index) => {
      const { context, status } = panels[index];
      const end = step >= model.steps;
      const current = Math.min(model.steps, step);
      if (atlas) drawTile(context, atlas, data.tile, model.offset + current);
      else drawRegion(context, model.positions, current, data.goal, colors[model.key]);
      const result = end ? (model.success ? 'success' : 'failure') : 'running';
      if (status.dataset.result !== result) {
        status.dataset.result = result;
        status.textContent = end
          ? `${model.success ? '✓ Success' : '× Failure'} · step ${model.steps}`
          : 'Running';
      }
    });
  }

  function updateButtons() {
    play.disabled = !scene?.ready || animation !== null;
    pause.disabled = animation === null;
  }

  function pausePlayback() {
    if (animation !== null) cancelAnimationFrame(animation);
    animation = null;
    updateButtons();
  }

  function startPlayback() {
    if (!scene?.ready || animation !== null) return;
    const playback = scene;
    let previous = performance.now();
    const finishMs = initialHoldMs + playback.lastFrame * playback.frameMs;
    const cycleMs = finishMs + finalHoldFrames * playback.frameMs;
    function tick(now) {
      if (scene !== playback) return;
      const phase = playback.phase + Math.max(0, now - previous);
      previous = now;
      if (playback.phase < finishMs) {
        // Draw the terminal frame before beginning its full hold, even after a delayed tick.
        playback.phase = Math.min(phase, finishMs);
      } else {
        playback.phase = phase >= cycleMs ? 0 : phase;
      }
      const frame = Math.min(playback.lastFrame, Math.floor(Math.max(0, playback.phase - initialHoldMs) / playback.frameMs));
      if (frame !== playback.frame) {
        playback.frame = frame;
        renderFrame();
      }
      animation = requestAnimationFrame(tick);
    }
    animation = requestAnimationFrame(tick);
    updateButtons();
  }

  function syncPlayback() {
    if (inView && scene?.wantsPlayback) startPlayback();
    else pausePlayback();
  }

  function showScene(index) {
    pausePlayback();
    const group = gallery[task];
    const example = group.cases[index];
    const data = displayedReplay(example);
    const label = sceneLabel(example, index);
    const [width, height] = data.tile || [224, 224];
    const grid = document.createElement('div');
    grid.className = 'demo-panels';
    grid.style.setProperty('--panel-count', data.models.length + Number(Boolean(data.atlas)));
    const goal = data.atlas ? createPanel('Goal reference', width, height, false) : null;
    if (goal) {
      goal.panel.classList.add('demo-goal');
      grid.append(goal.panel);
    }
    const panels = data.models.map(model => {
      const panel = createPanel(names[model.key], width, height, true);
      if (model.key === 'fork_jepa' || model.key === 'F') panel.panel.classList.add('demo-panel-fork');
      return panel;
    });
    grid.append(...panels.map(panel => panel.panel));
    const lastStep = Math.max(...data.models.map(model => model.steps));
    const stride = data.atlas ? 1 : 5;
    const current = scene = {
      data, panels, lastStep, stride, frame: 0, phase: 0,
      frameMs: data.atlas ? 80 : 120,
      lastFrame: Math.ceil(lastStep / stride),
      ready: false, wantsPlayback: !reducedMotion.matches
    };
    title.textContent = group.name + ' · ' + label;
    [...strip.children].forEach((button, buttonIndex) => button.setAttribute('aria-pressed', String(buttonIndex === index)));
    player.setAttribute('aria-label', title.textContent + ' model comparison');
    player.replaceChildren(grid);
    progress.max = Math.max(1, lastStep);
    progress.value = 0;
    stepLabel.textContent = `Physical step 0 / ${lastStep}`;
    updateButtons();

    function ready() {
      scene.ready = true;
      caption.textContent = goal
        ? 'Recorded simulator frames at matching physical steps'
        : 'Executed paths in the four dynamics zones · start dot and goal cross';
      renderFrame();
      updateButtons();
      syncPlayback();
    }

    if (!goal) {
      ready();
      return;
    }
    caption.textContent = 'Loading simulator frames…';
    const atlas = new Image();
    atlas.onload = () => {
      if (scene !== current) return;
      current.atlas = atlas;
      drawTile(goal.context, atlas, data.tile, 0);
      ready();
    };
    atlas.onerror = () => {
      if (scene === current) caption.textContent = 'This recording could not load. Choose another scene or try again.';
    };
    atlas.src = data.atlas;
  }

  function chooseTask(key) {
    task = key;
    strip.replaceChildren(...gallery[key].cases.map((example, index) => {
      const replay = displayedReplay(example);
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'example-tile';
      const results = replay.models.map(model => names[model.key] + ': ' + (model.success ? 'Success' : 'Failure'));
      button.setAttribute('aria-label', [gallery[key].name, sceneLabel(example, index), ...results].join(', '));
      button.setAttribute('aria-controls', 'demo-image');
      const preview = document.createElement('img');
      preview.src = replay.preview;
      preview.alt = '';
      preview.loading = 'lazy';
      const outcomes = document.createElement('span');
      outcomes.className = 'scene-outcomes';
      for (const model of replay.models) {
        const row = document.createElement('span');
        row.className = 'scene-outcome';
        const name = document.createElement('span');
        name.textContent = names[model.key];
        const status = document.createElement('span');
        status.className = 'scene-result';
        status.dataset.result = model.success ? 'success' : 'failure';
        status.textContent = model.success ? 'Success' : 'Failure';
        row.append(name, status);
        outcomes.append(row);
      }
      button.append(preview, outcomes);
      button.addEventListener('click', () => showScene(index));
      return button;
    }));
    strip.scrollLeft = 0;
    taskButtons.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.task === task)));
    showScene(0);
  }

  taskButtons.forEach(button => button.addEventListener('click', () => chooseTask(button.dataset.task)));
  play.addEventListener('click', () => {
    scene.wantsPlayback = true;
    startPlayback();
  });
  pause.addEventListener('click', () => {
    scene.wantsPlayback = false;
    pausePlayback();
  });
  reducedMotion.addEventListener('change', event => {
    if (event.matches) {
      scene.wantsPlayback = false;
      pausePlayback();
    }
  });
  if (window.IntersectionObserver) {
    const observer = new IntersectionObserver(([entry]) => {
      inView = entry.isIntersecting;
      syncPlayback();
    });
    observer.observe(player);
  }
  chooseTask(task);
})();
