// Free CPU inference using Magenta's pretrained 13 MB MelodyRNN.
const fs = require('fs');
async function compose(model, primer) {
  for (let attempt=0; attempt<3; attempt++) {
    const result=await model.continueSequence(primer,512,[0.55,0.7,0.85][attempt]);
    if (Array.isArray(result.notes) && result.notes.length>=8 &&
        Number.isFinite(result.totalQuantizedSteps) && result.totalQuantizedSteps>=100 && result.totalQuantizedSteps<=1000 &&
        result.notes.every(n=>Number.isInteger(n.pitch) && n.pitch>=0 && n.pitch<=127 &&
          Number.isInteger(n.quantizedStartStep) && n.quantizedStartStep>=0 &&
          Number.isInteger(n.quantizedEndStep) && n.quantizedEndStep>n.quantizedStartStep && n.quantizedEndStep<=result.totalQuantizedSteps)) return result;
    console.log(JSON.stringify({check:'MusicRNN candidate rejected',attempt:attempt+1,reason:'insufficient_or_invalid_notes'}));
  }
  throw new Error('MusicRNN exhausted three validated candidates');
}

async function main() {
  const tf = require('@tensorflow/tfjs');
  const {MusicRNN} = require('@magenta/music/node/music_rnn');
  await tf.setBackend('cpu');
  await tf.ready();
  const model = new MusicRNN('https://storage.googleapis.com/magentadata/js/checkpoints/music_rnn/basic_rnn');
  await model.initialize();
  // Newly composed seed phrase, not a borrowed song.
  // An original D-Dorian motif: mysterious, with a brighter natural sixth.
  const pitches = [62, 64, 65, 69, 71, 69, 67, 64];
  const primer = {quantizationInfo: {stepsPerQuarter: 4}, totalQuantizedSteps: 32,
    notes: pitches.map((pitch, i) => ({pitch, quantizedStartStep: i * 4, quantizedEndStep: i * 4 + 3}))};
  const result = await compose(model,primer);
  fs.writeFileSync(process.argv[2] || 'music-notes.json', JSON.stringify(result));
  model.dispose();
  console.log(JSON.stringify({check: 'Free CPU MusicRNN', passed: true, notes: result.notes.length}));
}
module.exports={compose};
if(require.main===module) main().catch(error => {console.error(error); process.exit(1);});
