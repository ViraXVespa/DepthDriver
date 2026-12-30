bump: patch
kind: fixed
ship: yes

The story-scene type's treatments kind options now carry the whole treatment vocabulary: block-glitch, posterise and negative — three post kinds the vocabulary holds, the scene check judges and the composite performs — stand saveable through the type in the shipped template, where before the save machinery refused a row naming any of them whole (`treatments row 7 kind: 'negative'`), because the type's declared options and the code's vocabulary were two lists while the check's own account states they are one list read three ways. A test pins the parity: the template's kind options are the vocabulary's keys, each with its label (issue #3074).
