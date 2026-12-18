// ─────────────────────────────────────────────────────────────────────
// vk-fx-math.ts —— 动画运行时数值核心。
//
// 提供 interpolate / spring / measureSpring / Easing 的确定性实现，供 shim.tsx
// 使用。数值语义与工单组件依赖的参考实现逐行对位，固定浮点运算顺序，
// 避免同一输入在不同帧率/调用顺序下产生漂移。
//
// 覆盖范围：
//   · interpolate：数值、单一「数字[+unit]」字符串、纯文本 step1 离散。
//   · spring：advance 时间步进，欠阻尼/临界阻尼。
//   · measureSpring：含 20 帧持续达标确认。
//   · Easing：step/linear/quad/cubic/poly/sin/circle/exp/elastic/back/spring/
//     bounce/bezier 及 in/out/inOut；bezier 用 Newton+二分求解。
//
// 修改本文件后跑 bench/fx_psnr.py 复核现有基线。
// ─────────────────────────────────────────────────────────────────────
export type EasingFn = (t: number) => number;

export type SpringConfig = {
  damping?: number;
  mass?: number;
  stiffness?: number;
  overshootClamping?: boolean;
};

type ExtrapolateType = 'extend' | 'identity' | 'clamp' | 'wrap';

export type InterpolateOptions = {
  extrapolateLeft?: ExtrapolateType;
  extrapolateRight?: ExtrapolateType;
  easing?: EasingFn | EasingFn[];
  output?: 'linear' | 'perceptual-scale';
  posterize?: number;
};

// ══════════════════════════ spring ══════════════════════════
// 移植自 spring-utils.js（advance/springCalculation，含缓存）

const defaultSpringConfig = {
  damping: 10,
  mass: 1,
  stiffness: 100,
  overshootClamping: false,
};

type Animation = {
  toValue: number;
  lastTimestamp: number;
  current: number;
  velocity: number;
  prevPosition: number;
};

const advanceCache: Record<string, Animation> = {};
function advance({animation, now, config}: {animation: Animation; now: number; config: SpringConfig & {damping: number; mass: number; stiffness: number}}): Animation {
  const {toValue, lastTimestamp, current, velocity} = animation;
  const deltaTime = Math.min(now - lastTimestamp, 64);
  if (config.damping <= 0) {
    throw new Error('Spring damping must be greater than 0, otherwise the spring() animation will never end, causing an infinite loop.');
  }
  const c = config.damping;
  const m = config.mass;
  const k = config.stiffness;
  const cacheKey = [toValue, lastTimestamp, current, velocity, c, m, k, now].join('-');
  if (advanceCache[cacheKey]) {
    return advanceCache[cacheKey];
  }
  const v0 = -velocity;
  const x0 = toValue - current;
  const zeta = c / (2 * Math.sqrt(k * m)); // damping ratio
  const omega0 = Math.sqrt(k / m); // undamped angular frequency of the oscillator (rad/ms)
  const omega1 = omega0 * Math.sqrt(1 - zeta ** 2); // exponential decay
  const t = deltaTime / 1000;
  const sin1 = Math.sin(omega1 * t);
  const cos1 = Math.cos(omega1 * t);
  // under damped
  const underDampedEnvelope = Math.exp(-zeta * omega0 * t);
  const underDampedFrag1 =
    underDampedEnvelope *
    (sin1 * ((v0 + zeta * omega0 * x0) / omega1) + x0 * cos1);
  const underDampedPosition = toValue - underDampedFrag1;
  // This looks crazy -- it's actually just the derivative of the oscillation function
  const underDampedVelocity =
    zeta * omega0 * underDampedFrag1 -
    underDampedEnvelope * (cos1 * (v0 + zeta * omega0 * x0) - omega1 * x0 * sin1);
  // critically damped
  const criticallyDampedEnvelope = Math.exp(-omega0 * t);
  const criticallyDampedPosition = toValue - criticallyDampedEnvelope * (x0 + (v0 + omega0 * x0) * t);
  const criticallyDampedVelocity = criticallyDampedEnvelope * (v0 * (t * omega0 - 1) + t * x0 * omega0 * omega0);
  const animationNode: Animation = {
    toValue,
    prevPosition: current,
    lastTimestamp: now,
    current: zeta < 1 ? underDampedPosition : criticallyDampedPosition,
    velocity: zeta < 1 ? underDampedVelocity : criticallyDampedVelocity,
  };
  advanceCache[cacheKey] = animationNode;
  return animationNode;
}

const calculationCache: Record<string, Animation> = {};
function springCalculation({frame, fps, config = {}}: {frame: number; fps: number; config?: SpringConfig}): Animation {
  const from = 0;
  const to = 1;
  const cacheKey = [frame, fps, config.damping, config.mass, config.overshootClamping, config.stiffness].join('-');
  if (calculationCache[cacheKey]) {
    return calculationCache[cacheKey];
  }
  let animation: Animation = {
    lastTimestamp: 0,
    current: from,
    toValue: to,
    velocity: 0,
    prevPosition: 0,
  };
  const frameClamped = Math.max(0, frame);
  const unevenRest = frameClamped % 1;
  for (let f = 0; f <= Math.floor(frameClamped); f++) {
    const time = (f / fps) * 1000;
    animation = advance({
      animation,
      now: time,
      config: {...defaultSpringConfig, ...config} as SpringConfig & {damping: number; mass: number; stiffness: number},
    });
  }
  if (unevenRest > 0) {
    animation = advance({
      animation,
      now: (frameClamped / fps) * 1000,
      config: {...defaultSpringConfig, ...config} as SpringConfig & {damping: number; mass: number; stiffness: number},
    });
  }
  calculationCache[cacheKey] = animation;
  return animation;
}

const measureSpringCache = new Map<string, number>();
export function measureSpring({fps, config = {}, threshold = 0.005}: {fps: number; config?: SpringConfig; threshold?: number}): number {
  if (typeof threshold !== 'number') {
    throw new TypeError(`threshold must be a number, got ${threshold} of type ${typeof threshold}`);
  }
  if (threshold === 0) {
    return Infinity;
  }
  if (threshold === 1) {
    return 0;
  }
  if (isNaN(threshold)) {
    throw new TypeError('Threshold is NaN');
  }
  if (!Number.isFinite(threshold)) {
    throw new TypeError('Threshold is not finite');
  }
  if (threshold < 0) {
    throw new TypeError('Threshold is below 0');
  }
  const cacheKey = [fps, config.damping, config.mass, config.overshootClamping, config.stiffness, threshold].join('-');
  if (measureSpringCache.has(cacheKey)) {
    return measureSpringCache.get(cacheKey)!;
  }
  if (typeof fps !== 'number' || !Number.isFinite(fps) || fps <= 0) {
    throw new Error('to the measureSpring() function, fps must be a positive finite number');
  }
  let frame = 0;
  let finishedFrame = 0;
  const calc = () => springCalculation({fps, frame, config});
  let animation = calc();
  const calcDifference = () => Math.abs(animation.current - animation.toValue);
  let difference = calcDifference();
  while (difference >= threshold) {
    frame++;
    animation = calc();
    difference = calcDifference();
  }
  // Since spring is bouncy, just because it's under the threshold we
  // cannot be sure it's done. We need to animate further until it stays in the
  // threshold for, say, 20 frames.
  finishedFrame = frame;
  for (let i = 0; i < 20; i++) {
    frame++;
    animation = calc();
    difference = calcDifference();
    if (difference >= threshold) {
      i = 0;
      finishedFrame = frame + 1;
    }
  }
  measureSpringCache.set(cacheKey, finishedFrame);
  return finishedFrame;
}

export function spring({
  frame: passedFrame,
  fps,
  config = {},
  from = 0,
  to = 1,
  durationInFrames: passedDurationInFrames,
  durationRestThreshold,
  delay = 0,
  reverse = false,
}: {
  frame: number;
  fps: number;
  config?: SpringConfig;
  from?: number;
  to?: number;
  durationInFrames?: number;
  durationRestThreshold?: number;
  delay?: number;
  reverse?: boolean;
}): number {
  if (passedDurationInFrames !== undefined && (!Number.isFinite(passedDurationInFrames) || passedDurationInFrames <= 0)) {
    throw new Error(`durationInFrames must be a positive finite number, got ${passedDurationInFrames}`);
  }
  if (typeof passedFrame !== 'number' || !Number.isFinite(passedFrame)) {
    throw new Error(`frame must be a finite number, got ${passedFrame}`);
  }
  if (typeof fps !== 'number' || !Number.isFinite(fps) || fps <= 0) {
    throw new Error('to spring(), fps must be a positive finite number');
  }
  const needsToCalculateNaturalDuration = reverse || typeof passedDurationInFrames !== 'undefined';
  const naturalDuration = needsToCalculateNaturalDuration
    ? measureSpring({fps, config, threshold: durationRestThreshold})
    : undefined;
  const naturalDurationGetter = needsToCalculateNaturalDuration
    ? {get: () => naturalDuration as number}
    : {
        get: () => {
          throw new Error('未计算自然时长：请检查 spring 配置或 durationInFrames');
        },
      };
  const reverseProcessed = reverse
    ? (passedDurationInFrames ?? naturalDurationGetter.get()) - passedFrame
    : passedFrame;
  const delayProcessed = reverseProcessed + (reverse ? delay : -delay);
  const durationProcessed =
    passedDurationInFrames === undefined
      ? delayProcessed
      : delayProcessed / (passedDurationInFrames / naturalDurationGetter.get());
  if (passedDurationInFrames && delayProcessed > passedDurationInFrames) {
    return to;
  }
  const spr = springCalculation({fps, frame: durationProcessed, config});
  const inner = config.overshootClamping
    ? to >= from
      ? Math.min(spr.current, to)
      : Math.max(spr.current, to)
    : spr.current;
  const interpolated = from === 0 && to === 1 ? inner : interpolate(inner, [0, 1], [from, to]);
  return interpolated;
}

// ══════════════════════════ bezier（Easing.bezier 求解器）══════════════════════════
// 移植自 bezier.js（同源 react-native Easing.js）

const NEWTON_ITERATIONS = 4;
const NEWTON_MIN_SLOPE = 0.001;
const SUBDIVISION_PRECISION = 0.0000001;
const SUBDIVISION_MAX_ITERATIONS = 10;
const kSplineTableSize = 11;
const kSampleStepSize = 1.0 / (kSplineTableSize - 1.0);
const float32ArraySupported = typeof Float32Array === 'function';

function a(aA1: number, aA2: number): number {
  return 1.0 - 3.0 * aA2 + 3.0 * aA1;
}
function b(aA1: number, aA2: number): number {
  return 3.0 * aA2 - 6.0 * aA1;
}
function c(aA1: number): number {
  return 3.0 * aA1;
}
function calcBezier(aT: number, aA1: number, aA2: number): number {
  return ((a(aA1, aA2) * aT + b(aA1, aA2)) * aT + c(aA1)) * aT;
}
function getSlope(aT: number, aA1: number, aA2: number): number {
  return 3.0 * a(aA1, aA2) * aT * aT + 2.0 * b(aA1, aA2) * aT + c(aA1);
}
function binarySubdivide({aX, _aA, _aB, mX1, mX2}: {aX: number; _aA: number; _aB: number; mX1: number; mX2: number}): number {
  let currentX;
  let currentT;
  let i = 0;
  let aA = _aA;
  let aB = _aB;
  do {
    currentT = aA + (aB - aA) / 2.0;
    currentX = calcBezier(currentT, mX1, mX2) - aX;
    if (currentX > 0.0) {
      aB = currentT;
    } else {
      aA = currentT;
    }
  } while (Math.abs(currentX) > SUBDIVISION_PRECISION && ++i < SUBDIVISION_MAX_ITERATIONS);
  return currentT;
}
function newtonRaphsonIterate(aX: number, _aGuessT: number, mX1: number, mX2: number): number {
  let aGuessT = _aGuessT;
  for (let i = 0; i < NEWTON_ITERATIONS; ++i) {
    const currentSlope = getSlope(aGuessT, mX1, mX2);
    if (currentSlope === 0.0) {
      return aGuessT;
    }
    const currentX = calcBezier(aGuessT, mX1, mX2) - aX;
    aGuessT -= currentX / currentSlope;
  }
  return aGuessT;
}
function bezier(mX1: number, mY1: number, mX2: number, mY2: number): EasingFn {
  if (!(mX1 >= 0 && mX1 <= 1 && mX2 >= 0 && mX2 <= 1)) {
    throw new Error('bezier x values must be in [0, 1] range');
  }
  const sampleValues = float32ArraySupported ? new Float32Array(kSplineTableSize) : new Array(kSplineTableSize);
  if (mX1 !== mY1 || mX2 !== mY2) {
    for (let i = 0; i < kSplineTableSize; ++i) {
      sampleValues[i] = calcBezier(i * kSampleStepSize, mX1, mX2);
    }
  }
  function getTForX(aX: number): number {
    let intervalStart = 0.0;
    let currentSample = 1;
    const lastSample = kSplineTableSize - 1;
    for (; currentSample !== lastSample && sampleValues[currentSample] <= aX; ++currentSample) {
      intervalStart += kSampleStepSize;
    }
    --currentSample;
    const dist = (aX - sampleValues[currentSample]) / (sampleValues[currentSample + 1] - sampleValues[currentSample]);
    const guessForT = intervalStart + dist * kSampleStepSize;
    const initialSlope = getSlope(guessForT, mX1, mX2);
    if (initialSlope >= NEWTON_MIN_SLOPE) {
      return newtonRaphsonIterate(aX, guessForT, mX1, mX2);
    }
    if (initialSlope === 0.0) {
      return guessForT;
    }
    return binarySubdivide({aX, _aA: intervalStart, _aB: intervalStart + kSampleStepSize, mX1, mX2});
  }
  return function (x: number): number {
    const clampedX = Math.min(1, Math.max(0, x));
    if (mX1 === mY1 && mX2 === mY2) {
      return clampedX; // linear
    }
    if (clampedX === 0) {
      return 0;
    }
    if (clampedX === 1) {
      return 1;
    }
    return calcBezier(getTForX(clampedX), mY1, mY2);
  };
}

// ══════════════════════════ Easing ══════════════════════════
// class 静态方法面与参考实现一致

const clampUnit = (t: number): number => Math.min(1, Math.max(0, t));
const springEasingDurationInFrames = 30;

export class Easing {
  static step0(n: number): number {
    return n > 0 ? 1 : 0;
  }
  static step1(n: number): number {
    return n >= 1 ? 1 : 0;
  }
  static linear(t: number): number {
    return t;
  }
  static ease(t: number): number {
    return Easing.bezier(0.42, 0, 1, 1)(t);
  }
  static quad(t: number): number {
    return t * t;
  }
  static cubic(t: number): number {
    return t * t * t;
  }
  static poly(n: number): EasingFn {
    return (t: number) => t ** n;
  }
  static sin(t: number): number {
    return 1 - Math.cos((t * Math.PI) / 2);
  }
  static circle(t: number): number {
    const u = clampUnit(t);
    return 1 - Math.sqrt(1 - u * u);
  }
  static exp(t: number): number {
    return 2 ** (10 * (t - 1));
  }
  static elastic(bounciness = 1): EasingFn {
    const p = bounciness * Math.PI;
    return (t: number) => 1 - Math.cos((t * Math.PI) / 2) ** 3 * Math.cos(t * p);
  }
  static back(s = 1.70158): EasingFn {
    return (t: number) => t * t * ((s + 1) * t - s);
  }
  static spring({allowTail = false, durationRestThreshold, ...config}: SpringConfig & {allowTail?: boolean; durationRestThreshold?: number} = {}): EasingFn {
    const easing: EasingFn = (t) => {
      if (t <= 0) {
        return 0;
      }
      if (!allowTail && t >= 1) {
        return 1;
      }
      if (allowTail) {
        return spring({
          fps: springEasingDurationInFrames,
          frame: t * measureSpring({fps: springEasingDurationInFrames, config, threshold: durationRestThreshold}),
          config,
        });
      }
      return spring({
        fps: springEasingDurationInFrames,
        frame: t * springEasingDurationInFrames,
        config,
        durationInFrames: springEasingDurationInFrames,
        durationRestThreshold,
      });
    };
    return Object.assign(easing, {vkfxShouldExtendRight: allowTail});
  }
  static bounce(t: number): number {
    const u = clampUnit(t);
    if (u < 1 / 2.75) {
      return 7.5625 * u * u;
    }
    if (u < 2 / 2.75) {
      const t2_ = u - 1.5 / 2.75;
      return 7.5625 * t2_ * t2_ + 0.75;
    }
    if (u < 2.5 / 2.75) {
      const t2_ = u - 2.25 / 2.75;
      return 7.5625 * t2_ * t2_ + 0.9375;
    }
    const t2 = u - 2.625 / 2.75;
    return 7.5625 * t2 * t2 + 0.984375;
  }
  static bezier(x1: number, y1: number, x2: number, y2: number): EasingFn {
    return bezier(x1, y1, x2, y2);
  }
  static in(easing: EasingFn): EasingFn {
    return easing;
  }
  static out(easing: EasingFn): EasingFn {
    return (t: number) => 1 - easing(1 - t);
  }
  static inOut(easing: EasingFn): EasingFn {
    return (t: number) => {
      if (t < 0.5) {
        return easing(t * 2) / 2;
      }
      return 1 - easing((1 - t) * 2) / 2;
    };
  }
}

// ══════════════════════════ interpolate ══════════════════════════
// 移植自 interpolate.js（数值全量 + 字符串「数字[+unit]」/ 纯文本 step1 离散 + 数值元组）

const angleUnits = new Set(['deg', 'rad', 'grad', 'turn']);
const lengthUnits = new Set([
  '%', 'cap', 'ch', 'cm', 'cqb', 'cqh', 'cqi', 'cqmax', 'cqmin', 'cqw', 'dvh', 'dvw', 'em', 'ex',
  'ic', 'in', 'lh', 'lvh', 'lvw', 'mm', 'pc', 'pt', 'px', 'q', 'rem', 'rlh', 'svh', 'svw', 'vb',
  'vh', 'vi', 'vmax', 'vmin', 'vw',
]);
const cssNumberRegex = /^([+-]?(?:\d+\.?\d*|\.\d+))([a-zA-Z%]+)?$/;

const normalizeNumber = (value: number): number => Math.round(value * 1000000) / 1000000;

class UnsupportedStringInterpolationValueError extends TypeError {}

type ParsedString = {kind: 'scale' | 'rotate' | 'translate'; value: number; unit: string | null};

function parseStringInterpolationValue(value: string): ParsedString {
  const match = cssNumberRegex.exec(value);
  if (match === null) {
    throw new UnsupportedStringInterpolationValueError(
      `Cannot interpolate "${value}" because "${value}" is not a supported scale, translate, or rotate value`,
    );
  }
  const unit = match[2] ?? null;
  const numberValue = Number(match[1]);
  if (!Number.isFinite(numberValue)) {
    throw new TypeError(`Cannot interpolate "${value}" because "${match[1]}" is not finite`);
  }
  if (unit === null) {
    return {kind: 'scale', value: numberValue, unit: null};
  }
  if (angleUnits.has(unit)) {
    return {kind: 'rotate', value: numberValue, unit};
  }
  if (lengthUnits.has(unit)) {
    return {kind: 'translate', value: numberValue, unit};
  }
  throw new TypeError(`Cannot interpolate "${value}" because "${unit}" is not a supported translate or rotate unit`);
}

const toSignedArea = (scale: number): number => {
  if (scale === 0) {
    return 0;
  }
  return Math.sign(scale) * scale * scale;
};
const fromSignedArea = (area: number): number => {
  if (area === 0) {
    return 0;
  }
  return Math.sign(area) * Math.sqrt(Math.abs(area));
};

function interpolateFunction(
  input: number,
  inputRange: [number, number],
  outputRange: [number, number],
  options: {extrapolateLeft: ExtrapolateType; extrapolateRight: ExtrapolateType; easing: EasingFn; output: 'linear' | 'perceptual-scale'},
): number {
  const {extrapolateLeft, extrapolateRight, easing, output} = options;
  let result = input;
  const [inputMin, inputMax] = inputRange;
  const [outputMin, outputMax] = outputRange;
  if (result < inputMin) {
    if (extrapolateLeft === 'identity') {
      return result;
    }
    if (extrapolateLeft === 'clamp') {
      result = inputMin;
    } else if (extrapolateLeft === 'wrap') {
      const range = inputMax - inputMin;
      result = ((((result - inputMin) % range) + range) % range) + inputMin;
    } else if (extrapolateLeft === 'extend') {
      // Noop
    }
  }
  if (result > inputMax) {
    if (extrapolateRight === 'identity') {
      return result;
    }
    if (extrapolateRight === 'clamp') {
      result = inputMax;
    } else if (extrapolateRight === 'wrap') {
      const range = inputMax - inputMin;
      result = ((((result - inputMin) % range) + range) % range) + inputMin;
    } else if (extrapolateRight === 'extend') {
      // Noop
    }
  }
  if (outputMin === outputMax) {
    return outputMin;
  }
  // Input Range
  result = (result - inputMin) / (inputMax - inputMin);
  // Easing
  result = easing(result);
  // Output Range
  if (output === 'perceptual-scale') {
    const signedAreaMin = toSignedArea(outputMin);
    const signedAreaMax = toSignedArea(outputMax);
    result = fromSignedArea(result * (signedAreaMax - signedAreaMin) + signedAreaMin);
  } else {
    result = result * (outputMax - outputMin) + outputMin;
  }
  return result;
}

function findRange(input: number, inputRange: number[]): number {
  let i;
  for (i = 1; i < inputRange.length - 1; ++i) {
    if (inputRange[i] >= input) {
      break;
    }
  }
  return i - 1;
}

const defaultEasing: EasingFn = (num) => num;

const resolveOutputOption = (output?: 'linear' | 'perceptual-scale'): 'linear' | 'perceptual-scale' => output ?? 'linear';

const shouldExtendRightForEasing = (easing: EasingFn): boolean => (easing as EasingFn & {vkfxShouldExtendRight?: boolean}).vkfxShouldExtendRight === true;

const resolveEasingForSegment = ({easing, segmentIndex}: {easing: EasingFn | EasingFn[] | undefined; segmentIndex: number}): EasingFn => {
  if (easing === undefined) {
    return defaultEasing;
  }
  if (typeof easing === 'function') {
    return easing;
  }
  return easing[segmentIndex];
};

const interpolateSegment = ({
  input,
  inputRange,
  outputRange,
  easing,
  extrapolateLeft,
  extrapolateRight,
  output,
}: {
  input: number;
  inputRange: [number, number];
  outputRange: [number, number];
  easing: EasingFn;
  extrapolateLeft: ExtrapolateType;
  extrapolateRight: ExtrapolateType;
  output: 'linear' | 'perceptual-scale';
}): number => {
  return interpolateFunction(input, inputRange, outputRange, {
    easing,
    extrapolateLeft,
    extrapolateRight:
      input > inputRange[1] && extrapolateRight === 'clamp' && shouldExtendRightForEasing(easing)
        ? 'extend'
        : extrapolateRight,
    output,
  });
};

const interpolateNumber = ({
  input,
  inputRange,
  outputRange,
  options,
}: {
  input: number;
  inputRange: number[];
  outputRange: number[];
  options?: InterpolateOptions;
}): number => {
  const output = resolveOutputOption(options?.output);
  if (inputRange.length === 1) {
    return outputRange[0];
  }
  const easingOption = options?.easing;
  let extrapolateLeft: ExtrapolateType = 'extend';
  if (options?.extrapolateLeft !== undefined) {
    extrapolateLeft = options.extrapolateLeft;
  }
  let extrapolateRight: ExtrapolateType = 'extend';
  if (options?.extrapolateRight !== undefined) {
    extrapolateRight = options.extrapolateRight;
  }
  const posterizedInput = options?.posterize === undefined ? input : Math.floor(input / options.posterize) * options.posterize;
  const range = findRange(posterizedInput, inputRange);
  const easing = resolveEasingForSegment({easing: easingOption, segmentIndex: range});
  let result = interpolateSegment({
    input: posterizedInput,
    inputRange: [inputRange[range], inputRange[range + 1]],
    outputRange: [outputRange[range], outputRange[range + 1]],
    easing,
    extrapolateLeft,
    extrapolateRight,
    output,
  });
  for (let segmentIndex = 0; segmentIndex < range; segmentIndex++) {
    const previousEasing = resolveEasingForSegment({easing: easingOption, segmentIndex});
    if (!shouldExtendRightForEasing(previousEasing)) {
      continue;
    }
    const previousSegmentEnd = inputRange[segmentIndex + 1];
    if (posterizedInput <= previousSegmentEnd) {
      continue;
    }
    const continuedSegmentValue = interpolateSegment({
      input: posterizedInput,
      inputRange: [inputRange[segmentIndex], previousSegmentEnd],
      outputRange: [outputRange[segmentIndex], outputRange[segmentIndex + 1]],
      easing: previousEasing,
      extrapolateLeft,
      extrapolateRight: 'extend',
      output,
    });
    result += continuedSegmentValue - outputRange[segmentIndex + 1];
  }
  return result;
};

const interpolateDiscreteString = ({
  input,
  inputRange,
  outputRange,
  options,
}: {
  input: number;
  inputRange: number[];
  outputRange: string[];
  options?: InterpolateOptions;
}): string => {
  if (inputRange.length === 1) {
    return outputRange[0];
  }
  for (let segmentIndex = 0; segmentIndex < inputRange.length - 1; segmentIndex++) {
    if (resolveEasingForSegment({easing: options?.easing, segmentIndex}) !== Easing.step1) {
      throw new TypeError('Non-numeric strings can only be interpolated using Easing.step1');
    }
  }
  const posterizedInput = options?.posterize === undefined ? input : Math.floor(input / options.posterize) * options.posterize;
  const inputMin = inputRange[0];
  const inputMax = inputRange[inputRange.length - 1];
  let resolvedInput = posterizedInput;
  if (resolvedInput < inputMin) {
    if (options?.extrapolateLeft === 'identity') {
      throw new TypeError('extrapolateLeft: "identity" is not supported for non-numeric strings');
    }
    if (options?.extrapolateLeft === 'wrap') {
      const wrapRange = inputMax - inputMin;
      resolvedInput = ((((resolvedInput - inputMin) % wrapRange) + wrapRange) % wrapRange) + inputMin;
    } else {
      return outputRange[0];
    }
  }
  if (resolvedInput > inputMax) {
    if (options?.extrapolateRight === 'identity') {
      throw new TypeError('extrapolateRight: "identity" is not supported for non-numeric strings');
    }
    if (options?.extrapolateRight === 'wrap') {
      const wrapRange = inputMax - inputMin;
      resolvedInput = ((((resolvedInput - inputMin) % wrapRange) + wrapRange) % wrapRange) + inputMin;
    } else {
      return outputRange[outputRange.length - 1];
    }
  }
  const range = findRange(resolvedInput, inputRange);
  return resolvedInput >= inputRange[range + 1] ? outputRange[range + 1] : outputRange[range];
};

const interpolateString = ({
  input,
  inputRange,
  outputRange,
  options,
}: {
  input: number;
  inputRange: number[];
  outputRange: (string | number)[];
  options?: InterpolateOptions;
}): string => {
  // 口径：每个输出为「单一 数字[+unit]」（scale/rotate/translate）或裸 number → 数值插值+单位还原；
  // 含不可解析文本 → 由调用方退回 step1 离散（与参考实现同语义）。
  const parsed: (ParsedString | {raw: number})[] = outputRange.map((o) => {
    if (typeof o === 'number') {
      return {raw: o} as ParsedString | {raw: number};
    }
    return parseStringInterpolationValue(o);
  });
  const kind = 'raw' in (parsed[0] as object) ? 'scale' : (parsed[0] as ParsedString).kind;
  for (const p of parsed) {
    if ('raw' in p) {
      continue; // 裸 number 视作 scale 的数值部分
    }
    if ((p as ParsedString).kind !== kind) {
      throw new TypeError(`Cannot interpolate ${kind} values with ${(p as ParsedString).kind} values`);
    }
  }
  const value = interpolateNumber({
    input,
    inputRange,
    outputRange: parsed.map((p) => ('raw' in p ? p.raw : (p as ParsedString).value)),
    options,
  });
  const firstWithUnit = parsed.find((p) => !('raw' in p)) as ParsedString | undefined;
  const u = firstWithUnit && firstWithUnit.kind !== 'scale' ? firstWithUnit.unit : null;
  return `${normalizeNumber(value)}${u ?? ''}`;
};

const validateTupleOutputRange = (outputRange: number[][]): number => {
  const dimensions = outputRange[0]?.length;
  if (dimensions === undefined) {
    throw new Error('outputRange must have at least 1 element');
  }
  if (dimensions === 0) {
    throw new TypeError('outputRange tuples must contain at least 1 number');
  }
  for (const output of outputRange) {
    if (output.length !== dimensions) {
      throw new TypeError(`outputRange tuples must all have the same length, but got ${dimensions} and ${output.length}`);
    }
    for (const value of output) {
      if (typeof value !== 'number' || !Number.isFinite(value)) {
        throw new TypeError(`outputRange tuples must contain only finite numbers, but got [${output.join(',')}]`);
      }
    }
  }
  return dimensions;
};

const interpolateTuple = ({
  input,
  inputRange,
  outputRange,
  options,
}: {
  input: number;
  inputRange: number[];
  outputRange: number[][];
  options?: InterpolateOptions;
}): number[] => {
  const dimensions = validateTupleOutputRange(outputRange);
  const result: number[] = new Array(dimensions);
  for (let i = 0; i < dimensions; i++) {
    result[i] = interpolateNumber({input, inputRange, outputRange: outputRange.map((o) => o[i]), options});
  }
  return result;
};

const checkInfiniteRange = (name: string, range: number[]): void => {
  if (range.length > 0 && (range[0] === Infinity || range[range.length - 1] === -Infinity)) {
    throw new Error(`${name} must not start or end with an infinite value`);
  }
};

const checkValidInputRange = (inputRange: number[]): void => {
  if (inputRange.length < 2) {
    throw new Error('inputRange must have at least 2 elements');
  }
  for (let i = 1; i < inputRange.length; i++) {
    if (inputRange[i] <= inputRange[i - 1]) {
      throw new Error('inputRange must be in ascending order');
    }
    if (!Number.isFinite(inputRange[i])) {
      throw new Error('inputRange must contain only finite values');
    }
  }
};

export function interpolate(
  input: number,
  inputRange: number[],
  outputRange: number[] | (string | number)[] | number[][],
  options?: InterpolateOptions,
): number | string | number[] {
  if (typeof input === 'undefined') {
    throw new Error('input can not be undefined');
  }
  if (typeof inputRange === 'undefined') {
    throw new Error('inputRange can not be undefined');
  }
  if (typeof outputRange === 'undefined') {
    throw new Error('outputRange can not be undefined');
  }
  if (inputRange.length !== outputRange.length) {
    throw new Error(`inputRange (${inputRange.length}) and outputRange (${outputRange.length}) must have the same length`);
  }
  checkInfiniteRange('inputRange', inputRange);
  checkValidInputRange(inputRange);
  if (options?.easing !== undefined) {
    if (typeof options.easing === 'function') {
      // ok
    } else if (!Array.isArray(options.easing) || options.easing.length !== inputRange.length - 1) {
      throw new Error(`easing array must have ${inputRange.length - 1} elements (one per segment)`);
    }
  }
  if (options?.posterize !== undefined && (!Number.isFinite(options.posterize) || options.posterize <= 0)) {
    throw new Error('posterize must be a positive finite number');
  }
  if (typeof input !== 'number') {
    throw new TypeError('Cannot interpolate an input which is not a number');
  }
  if (!Array.isArray(outputRange)) {
    throw new Error('outputRange must contain only numbers');
  }
  const hasStringOutput = outputRange.some((output) => typeof output === 'string');
  if (hasStringOutput) {
    if (!outputRange.every((output) => typeof output === 'string' || typeof output === 'number')) {
      throw new TypeError('outputRange must contain only numbers, or supported scale, translate, and rotate strings');
    }
    try {
      return interpolateString({input, inputRange, outputRange, options});
    } catch (error) {
      if (!outputRange.every((output) => typeof output === 'string')) {
        throw error;
      }
      const hasNonNumericString = outputRange.some((output) => {
        try {
          parseStringInterpolationValue(output);
          return false;
        } catch (parseError) {
          return parseError instanceof UnsupportedStringInterpolationValueError;
        }
      });
      if (!hasNonNumericString) {
        throw error;
      }
      return interpolateDiscreteString({input, inputRange, outputRange: outputRange as string[], options});
    }
  }
  if (outputRange.every((output) => Array.isArray(output))) {
    return interpolateTuple({input, inputRange, outputRange: outputRange as number[][], options});
  }
  if (!outputRange.every((output) => typeof output === 'number')) {
    throw new TypeError('outputRange must contain only numbers, numeric tuples, or supported scale, translate, and rotate strings');
  }
  checkInfiniteRange('outputRange', outputRange as number[]);
  return interpolateNumber({input, inputRange, outputRange: outputRange as number[], options});
}
