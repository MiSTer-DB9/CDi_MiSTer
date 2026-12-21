# LLM generated code

The first usage of ChatGPT occurred during revision 015f5a40, where it
was used to help with the inclusion of MPEG-1 Audio Layer I.
I've struggled a lot and didn't knew where to start. Months of struggle
were fixed in 8 minutes. I'm thankful for that.

With revision 9485957e I did AI let touch the simulation tools. The simulation speed
was doubled which helped a lot. A scripting engine was also introduced, to simulate
button presses.

With revision 155a3ee9, the SIL (Software in the loop) integration test
was introduced. It contains a large collection of analysis tools to check
for regressions in the core. Most of the Python code was written with the help of AI.
And future work on the SIL will also be performed with AI assistance.

With revision fb168a2f an AI agent was used to perform automatic hardware fuzzing since I've struggled with this topic for a long time.
Some of the code in `rtl/mpeg/fmv/mpeg_video.sv` in that commit was AI generated.

AI was used to generate the VFD display segments separation.

## Notes from Slamy

I see the usage of coding agents as a double edged sword. On the one hand it helps a lot with writing
"throw away tools" since the quality is not that relevant. But when it comes to creating something that
can still be maintained by a human developer, coding agents are a problem. It is not our code any longer,
it is the one of the machine and verifying the incredibly bloated code they produce is "torture".

I tell my colleagues at work that as soon as these tools - that are obviously hosted remotely - are taken away from us,
we are no longer able to maintain the LLM written code without investing lots of labour in getting a deeper understanding again.

Since this is my hobby project, I can't allow that to happen. AI will mostly be used to accelerate verification
of accuracy and as a data analysis tool.

I don't intend to have devoted 2 years of my life to suddenly be taken away by machines.

