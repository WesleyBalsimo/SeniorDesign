## Main Flow

```mermaid
flowchart TD
    A([Power Up]) --> B[Run Calibration]
    B --> C[Set Both Motors to Passive]
    C --> D{XY Coordinate<br/>Received?}
    D -- No --> D
    D -- Yes --> E["Calculate Steps and Start Timers<br/>Steps = (New - Current) × Steps per Position<br/>Initialize Frequency, Reset Counts to 0"]
    E --> F["Run Motors with Linear Speed Curve<br/>Main Loop Raises Frequency<br/>(see ISR diagram)"]
    F --> G{Count > Steps<br/>to Move?}
    G -- No --> F
    G -- Yes --> H["Stop Motors and Update Position<br/>Stop Interrupts, Running Flag = 0, Count = 0<br/>Set Current Position, Increment Move Counter"]
    H --> I{Moves > 10?}
    I -- Yes --> B
    I -- No --> D
```

## Calibration Subroutine

```mermaid
flowchart TD
    A([Start Calibration]) --> B["Run Motors at Constant Speed<br/>(same interrupt setup)"]
    B --> C{Limit Switches<br/>Tripped?}
    C -- No --> B
    C -- Yes --> D[Stop Motors]
    D --> E[Set Position = 0]
    E --> F([Return])
```

## Interrupt Service Routine (ISR)

```mermaid
flowchart TD
    A([Timer Interrupt Fires]) --> B[Increment Count]
    B --> C[Set Running Flag = 1]
    C --> D["Step Index = Count mod Number of Steps"]
    D --> E[Set GPIO Pins Based on Step Index]
    E --> F[Save Count to Global Variable]
    F --> G([Return to Main Loop])
```
