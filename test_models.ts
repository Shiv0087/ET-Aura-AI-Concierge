import { GoogleGenAI } from '@google/genai';
import dotenv from 'dotenv';
import * as types from '@google/genai';

dotenv.config();

const apiKey = process.env.GOOGLE_API_KEY;
if (!apiKey) {
    console.error("No API Key found");
    process.exit(1);
}

const ai = new GoogleGenAI({ apiKey });

const modelsToTest = [
    'gemini-2.5-flash-native-audio-latest',
];

async function testConnection(modelName: string) {
    console.log(`Testing model: ${modelName}`);
    try {
        const session = await ai.live.connect({
            model: modelName,
            config: {
                responseModalities: [types.Modality.AUDIO],
            },
            callbacks: {
                onopen: () => console.log('Connected'),
                onmessage: () => { },
                onclose: () => console.log('Closed'),
                onerror: (e) => console.log('Error:', e),
            }
        });
        console.log(`SUCCESS: Connected to ${modelName}`);
        session.close();
        return true;
    } catch (e: any) {
        console.log(`FAILED: ${modelName} - ${e.message}`);
        return false;
    }
}

async function main() {
    for (const model of modelsToTest) {
        await testConnection(model);
    }
}

main();
