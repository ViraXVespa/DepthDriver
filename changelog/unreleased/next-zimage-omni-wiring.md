bump: patch
ship: yes
kind: fixed

The zimage-turbo-edit workflow's picture now feeds both of its Omni text encoders (the image1 and VAE inputs), and the Fun ControlNet patch stands removed from its graph. The patch was the fed picture's only path into the run: its conditioning printed grid and checkerboard texture into flat regions and carried none of the picture's content, so an edit came back rearranged. Fed through the encoders, the picture's layout and colours stand as given and the flat regions come back clean. The zimage still keeps its own ControlNet steering, and the pair guard records the difference with its reason.
