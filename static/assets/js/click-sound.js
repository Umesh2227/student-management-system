// click-sound.js
// Enhanced: Debug logs and robust audio play for button clicks

const clickAudio = new Audio('/static/assets/sounds/click.mp3.wav');
clickAudio.preload = 'auto';
clickAudio.load();

document.addEventListener('DOMContentLoaded', function() {
        document.body.addEventListener('click', function(e) {
            // Play sound for button, input[type=submit], or anchor elements
            const tag = e.target.tagName.toLowerCase();
            const isButton = tag === 'button';
            const isSubmit = tag === 'input' && e.target.type === 'submit';
            const isAnchor = tag === 'a';
            if (isButton || isSubmit || isAnchor) {
                console.log('Clickable element clicked! Attempting to play sound.');
                clickAudio.currentTime = 0;
                const playPromise = clickAudio.play();
                if (playPromise !== undefined) {
                    playPromise.then(_ => {
                        console.log('Sound played successfully.');
                    }).catch(error => {
                        console.error('Sound play failed:', error);
                    });
                }
            }
        });
    });
