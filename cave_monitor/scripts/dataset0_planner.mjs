import fs from 'node:fs';
import readline from 'node:readline';
import {plan} from '../dist/planner-worker.js';
const navigation=JSON.parse(fs.readFileSync(new URL('../dist/assets/navigation.json',import.meta.url)));
for await (const line of readline.createInterface({input:process.stdin})) {
 try {const m=JSON.parse(line);process.stdout.write(JSON.stringify(plan({...m,navigation}))+'\n');}
 catch(e){process.stdout.write(JSON.stringify({error:e.message})+'\n');}
}
