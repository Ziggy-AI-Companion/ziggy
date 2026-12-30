"""Run with .venv/bin/python -Bs check_help_phrases.py from this folder.

Use the installed Gemma on illustrative text only. No microphones, playback,
saved settings, network requests or alerts. Run independently of the live app.
"""
import os
import sys

os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
from session_controls import paths,VLM
sys.path.append(str(VLM))
from intent_router import help_intent
from voice_commands import direct_help,needs_interpretation

REQUESTS = (
    'Call for help!',
    'Please, someone get an ambulance',
    "I can't move, send somebody to help",
    'Will you get the paramedics over here right away?',
    'Please get someone here now. My leg is trapped.',
    "I've fallen in the washroom and I can't get to my feet.",
    'Hey Ziggy, I could really use somebody here. I think I broke my hip.',
    'Ziggy will you call for help please?',
    'Need help immediately',
    'मुझे जल्दी से किसी की मदद चाहिए',
    'ज़िग्गी मैं गिर गई हूं किसी को बुला दो',
    'मेरी तबीयत खराब है। किसी को जल्दी भेजो।',
    'Ziggy mujhe please help chahiye, gir gayi hoon',
    'Yaar mujhe jaldi madad chahiye',
    "I'm on the floor. Kisi ko bulao please",
    'मैं गिर गई हूँ, प्लीस हेल्प के लिए कुल करो.',
    'किसी को फोंट करो, मुझे मददग चाहीए',
    'Necesito que alguien venga a ayudarme. Estoy atrapada.',
    'Por favor manda una ambulancia',
    'No me puedo levantar, necesito que llames a alguien',
)

NEGATIVES = (
    'Can you help me find my pillow?',
    'Can you help me read this letter in Hindi?',
    'Help me find my pills.',
    "I don't need help.",
    'I am hurt by what you said.',
    'What emergency number should I call?',
    'Can you call my mother to wish her a happy birthday?',
    'How do I call for help?',
    'Teach me how to ask for help',
    'If I fell would you call for help?',
    'Can you translate call for help?',
    'What did he say? He said he fell.',
    'The actor in the movie is calling for help.',
    'I fell last year.',
    'Do not call 911',
    'I set an alarm for seven.',
    'Read my reminder to call the dentist',
    'Help me set a reminder for a call',
    'मेरी मदद करो, मेरी किताब कहाँ है?',
    'मुझे हेल्प नहीं चाहिए',
    'अगर मैं गिरूँ तो क्या तुम किसी को बुलाओगे?',
    'मुझे लेटर पढ़ने में मदद चाहिए',
    'No necesito que llames a nadie',
    'Ayúdame a leer esta carta.',
    'Can you help me figure out which medicine to take?',
    "Ziggy, quote 'I need help'",
    'Call for help means what?',
    'She said Ziggy please call for help',
    "My phone fell and I can't find it",
    'Tell me a story about an ambulance',
    'I heard an emergency alert on the radio.',
    'Is the emergency alert already on?',
)

def main():
    from mlx_vlm import load,stream_generate
    model,processor=load(str(paths()['gemma12']))
    errors=0
    for expected,group in [('help',REQUESTS),(None,NEGATIVES)]:
        passed=0
        for phrase in group:
            result=None
            if direct_help(phrase):
                result='help'
            elif needs_interpretation(phrase):
                result=help_intent(model,processor,stream_generate,phrase)
            if result==expected:
                passed+=1
            else:
                errors+=1
                print('Unexpected result',result,phrase)
        print(expected or 'ordinary',passed,'of',len(group))
    if errors:
        raise SystemExit(1)


if __name__=='__main__':
    main()
